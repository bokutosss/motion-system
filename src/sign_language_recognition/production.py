import os
from pathlib import Path
from urllib.parse import urlsplit

import joblib
import mediapipe as mp
from sklearn.ensemble import RandomForestClassifier

from .constants import DATA_PATH, MODEL_PATH
from .model import load_model
from .session_pool import RecognitionSessionPool
from .service import RecognitionService
from .web import create_app


def _read_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def create_production_app():
    model_path = Path(os.getenv("SIGNWISE_MODEL_PATH", MODEL_PATH))
    data_path = Path(os.getenv("SIGNWISE_DATA_PATH", DATA_PATH))
    if not model_path.is_file():
        raise FileNotFoundError(f"Trained model not found: {model_path}")

    min_confidence = float(os.getenv("SIGNWISE_MIN_CONFIDENCE", "0.65"))
    if not 0 <= min_confidence <= 1:
        raise ValueError("SIGNWISE_MIN_CONFIDENCE must be between 0 and 1.")

    allowed_origin = os.getenv("SIGNWISE_ALLOWED_ORIGIN", "").strip().rstrip("/")
    if allowed_origin:
        parsed_origin = urlsplit(allowed_origin)
        if (parsed_origin.scheme != "https" or not parsed_origin.netloc
                or parsed_origin.path not in ("", "/")
                or parsed_origin.query or parsed_origin.fragment):
            raise ValueError(
                "SIGNWISE_ALLOWED_ORIGIN must be an HTTPS origin."
            )

    enable_training = _read_bool("SIGNWISE_ENABLE_TRAINING_API")
    training_token = os.getenv("SIGNWISE_TRAINING_TOKEN")
    if enable_training and not training_token:
        raise ValueError(
            "SIGNWISE_TRAINING_TOKEN is required when the training API is enabled."
        )

    classifier = load_model(model_path, joblib)

    def make_service():
        return RecognitionService(
            mp=mp,
            classifier=classifier,
            joblib=joblib,
            classifier_type=RandomForestClassifier,
            data_path=str(data_path),
            model_path=str(model_path),
            min_confidence=min_confidence,
        )

    max_sessions = int(os.getenv("SIGNWISE_MAX_SESSIONS", "2"))
    idle_timeout = int(os.getenv("SIGNWISE_SESSION_IDLE_SECONDS", "900"))
    if max_sessions < 1 or idle_timeout < 1:
        raise ValueError("Session capacity and idle timeout must be positive.")

    first_service = make_service()
    pool = RecognitionSessionPool(
        make_service,
        first_service,
        max_sessions=max_sessions,
        idle_timeout=idle_timeout,
    )
    app = create_app(
        first_service,
        service_resolver=pool.resolve,
        allowed_origin=allowed_origin,
        enable_training=enable_training,
        training_token=training_token,
    )
    app.extensions["recognition_session_pool"] = pool
    return app


app = create_production_app()
