import hmac
import os
import secrets
import threading
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from .model import load_model
from .service import RecognitionService
from .auth import init_auth_app
from .extensions import csrf, db, migrate
from .learning import learning, seed_initial_content


class APIServiceError(Exception):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


def create_app(service, *, service_resolver=None, allowed_origin=None,
               enable_training=True, training_token=None, database_url=None):
    app = Flask(__name__)
    database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///signwise.db")
    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://", "postgresql+psycopg://", 1
        )
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_urlsafe(32),
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("RENDER") == "true",
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_SECURE=os.getenv("RENDER") == "true",
        WTF_CSRF_TIME_LIMIT=3600,
    )
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    init_auth_app(app)
    app.register_blueprint(learning)
    allowed_origin = allowed_origin.rstrip("/") if allowed_origin else None

    def request_service():
        return service_resolver(request) if service_resolver else service

    def training_denial():
        if not enable_training:
            return jsonify({"error": "Model collection and training are disabled."}), 403
        if training_token:
            expected = f"Bearer {training_token}"
            provided = request.headers.get("Authorization", "")
            if not hmac.compare_digest(provided, expected):
                return jsonify({"error": "Authentication required."}), 401
        return None

    @app.after_request
    def add_cors_headers(response):
        if allowed_origin and request.headers.get("Origin") == allowed_origin:
            response.headers["Access-Control-Allow-Origin"] = allowed_origin
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = (
                "Content-Type, X-Session-ID, Authorization"
            )
            response.headers.add("Vary", "Origin")
        return response

    @app.errorhandler(APIServiceError)
    def handle_api_service_error(error):
        return jsonify({"error": str(error)}), error.status_code

    @app.errorhandler(413)
    def handle_oversized_frame(_error):
        return jsonify({"error": "Request exceeds the 2 MB limit."}), 413

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/healthz")
    def health():
        return jsonify({
            "status": "ok",
            "model_ready": service.classifier is not None,
        })

    @app.get("/api/status")
    def status():
        return jsonify(request_service().status())

    @app.post("/api/frame")
    def frame():
        try:
            result = request_service().process_jpeg(request.get_data(cache=False))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(result)

    @app.post("/api/collect")
    def collect():
        denial = training_denial()
        if denial:
            return denial
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "A JSON letter is required."}), 400
        try:
            result = request_service().start_collection(payload.get("letter"))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(result)

    @app.post("/api/collect/cancel")
    def cancel_collection():
        denial = training_denial()
        if denial:
            return denial
        return jsonify(request_service().cancel_collection())

    @app.post("/api/action")
    def action():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "A text action is required."}), 400
        try:
            result = request_service().action(payload.get("action"))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(result)

    @app.post("/api/train")
    def train():
        denial = training_denial()
        if denial:
            return denial
        try:
            result = request_service().train()
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 422
        return jsonify(result)

    for endpoint in ("frame", "collect", "cancel_collection", "action", "train"):
        csrf.exempt(app.view_functions[endpoint])

    @app.cli.command("init-db")
    def init_db_command():
        """Create tables and seed content for a new local database."""
        with app.app_context():
            db.create_all()
            seed_initial_content()
        print("Database tables are ready.")

    @app.cli.command("seed-content")
    def seed_content_command():
        """Seed the initial learning content after database migrations."""
        with app.app_context():
            seed_initial_content()
        print("Initial learning content is ready.")

    return app


def run_server(args, mp, joblib, classifier_type):
    data_path = args.data
    model_path = args.model
    classifier = None
    if Path(model_path).exists():
        classifier = load_model(model_path, joblib)

    service = RecognitionService(
        mp=mp,
        classifier=classifier,
        joblib=joblib,
        classifier_type=classifier_type,
        data_path=data_path,
        model_path=model_path,
        min_confidence=args.min_confidence,
    )
    app = create_app(service)
    with app.app_context():
        db.create_all()
        seed_initial_content()
    url = f"http://127.0.0.1:{args.port}"
    print(f"[web] FSL Sign Reader available at {url}")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    try:
        app.run(
            host=args.host,
            port=args.port,
            debug=False,
            use_reloader=False,
            threaded=True,
        )
    finally:
        service.close()
