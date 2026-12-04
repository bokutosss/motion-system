from functools import wraps
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

import click
from alembic.runtime.migration import MigrationContext
from alembic.config import Config
from alembic.script import ScriptDirectory
from email_validator import EmailNotValidError, validate_email
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf import FlaskForm
from sqlalchemy import inspect, or_
from sqlalchemy.exc import IntegrityError
from wtforms import BooleanField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Regexp

from .extensions import db, login_manager
from .models import SystemSetting, User


auth = Blueprint("auth", __name__)
SUPER_ADMIN_INIT_KEY = "initial_super_admin_initialized"


class RegisterForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(max=120)])
    username = StringField(
        "Username",
        validators=[
            DataRequired(), Length(min=3, max=40),
            Regexp(r"^[A-Za-z0-9_.-]+$", message="Use letters, numbers, dots, dashes, or underscores."),
        ],
    )
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=254)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=12, max=128)])
    confirm_password = PasswordField(
        "Confirm password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Create account")


class LoginForm(FlaskForm):
    identity = StringField("Email or username", validators=[DataRequired(), Length(max=254)])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Remember me")
    submit = SubmitField("Sign in")


class ProfileForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(max=120)])
    username = StringField(
        "Username",
        validators=[
            DataRequired(), Length(min=3, max=40),
            Regexp(r"^[A-Za-z0-9_.-]+$", message="Use letters, numbers, dots, dashes, or underscores."),
        ],
    )
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=254)])
    submit = SubmitField("Save profile")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("Current password", validators=[DataRequired()])
    new_password = PasswordField(
        "New password", validators=[DataRequired(), Length(min=12, max=128)]
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[DataRequired(), EqualTo("new_password", message="Passwords must match.")],
    )
    submit = SubmitField("Change password")


def _safe_next_url(target):
    if not target:
        return None
    ref = urlsplit(urljoin(request.host_url, target))
    if ref.scheme in {"http", "https"} and ref.netloc == request.host:
        return target
    return None


def _default_login_destination(user):
    if user.role in {"admin", "super_admin"}:
        return url_for("learning.platform_home", _anchor="admin-panel")
    return url_for("auth.profile")


def _verify_super_admin_schema():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    if not {"user", "system_setting"}.issubset(tables):
        raise click.ClickException(
            "The application schema is missing. Run the production migrations first."
        )

    user_columns = {column["name"] for column in inspector.get_columns("user")}
    required_columns = {
        "id", "full_name", "username", "email", "password_hash", "role",
        "active", "created_at",
    }
    if not required_columns.issubset(user_columns):
        raise click.ClickException(
            "The user table is missing required account fields. Run the production migrations."
        )

    migration_directory = Path(__file__).resolve().parents[2] / "migrations"
    if not migration_directory.is_dir():
        raise click.ClickException("The deployed database migrations are unavailable.")
    config = Config()
    config.set_main_option("script_location", str(migration_directory))
    expected_heads = set(ScriptDirectory.from_config(config).get_heads())
    if not expected_heads:
        raise click.ClickException("No database migration revisions were found.")
    with db.engine.connect() as connection:
        current_heads = set(MigrationContext.configure(connection).get_current_heads())
    if current_heads != expected_heads:
        raise click.ClickException(
            "Database migrations are not up to date. Run "
            "`flask --app sign_language_recognition.production db upgrade` first."
        )


def roles_required(*roles):
    def decorate(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Administrator access required."}), 403
                flash("You are not authorized to view that page.", "error")
                return redirect(url_for("auth.profile"))
            return view(*args, **kwargs)
        return wrapped
    return decorate


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/"):
        return jsonify({"error": "Authentication required."}), 401
    return redirect(url_for("auth.login", next=request.full_path))


@auth.get("/register")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("auth.profile"))
    form = RegisterForm()
    return render_template("auth/register.html", form=form)


@auth.post("/register")
def create_account():
    if current_user.is_authenticated:
        return redirect(url_for("auth.profile"))
    form = RegisterForm()
    if not form.validate_on_submit():
        return render_template("auth/register.html", form=form), 400

    username = form.username.data.strip().lower()
    email = form.email.data.strip().lower()
    if db.session.query(User.id).filter(
        or_(User.username == username, User.email == email)
    ).first():
        flash("That username or email is already registered.", "error")
        return render_template("auth/register.html", form=form), 409

    user = User(
        full_name=form.full_name.data.strip(),
        username=username,
        email=email,
        role="user",
    )
    user.set_password(form.password.data)
    db.session.add(user)
    db.session.commit()
    login_user(user)
    flash("Your account is ready.", "success")
    return redirect(url_for("auth.profile"))


@auth.get("/login")
def login():
    if current_user.is_authenticated:
        return redirect(_default_login_destination(current_user))
    return render_template("auth/login.html", form=LoginForm())


@auth.post("/login")
def sign_in():
    if current_user.is_authenticated:
        return redirect(url_for("auth.profile"))
    form = LoginForm()
    if not form.validate_on_submit():
        return render_template("auth/login.html", form=form), 400

    identity = form.identity.data.strip().lower()
    user = User.query.filter(
        or_(User.email == identity, User.username == identity)
    ).first()
    if user is None or not user.active or not user.check_password(form.password.data):
        flash("The sign-in details were not accepted.", "error")
        return render_template("auth/login.html", form=form), 401

    login_user(user, remember=form.remember.data, fresh=True)
    destination = _safe_next_url(request.args.get("next"))
    flash("Welcome back.", "success")
    return redirect(destination or _default_login_destination(user))


@auth.post("/logout")
@login_required
def sign_out():
    logout_user()
    flash("You have signed out.", "success")
    return redirect(url_for("auth.login"))


@auth.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        username = form.username.data.strip().lower()
        email = form.email.data.strip().lower()
        duplicate = User.query.filter(
            User.id != current_user.id,
            or_(User.username == username, User.email == email),
        ).first()
        if duplicate:
            flash("That username or email is already in use.", "error")
        else:
            current_user.full_name = form.full_name.data.strip()
            current_user.username = username
            current_user.email = email
            db.session.commit()
            flash("Your profile has been updated.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html", form=form)


@auth.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash("The current password was not accepted.", "error")
            return render_template("auth/change_password.html", form=form), 400
        current_user.set_password(form.new_password.data)
        db.session.commit()
        flash("Your password has been changed.", "success")
        return redirect(url_for("auth.profile"))
    return render_template("auth/change_password.html", form=form)


@auth.cli.command("create-super-admin")
def create_super_admin():
    """Create the first Super Admin after validating the production schema."""
    _create_super_admin_account(
        prompt_text=lambda label: click.prompt(label),
        prompt_password=lambda: click.prompt(
            "Password (minimum 12 characters)",
            hide_input=True,
            confirmation_prompt=True,
        ),
        confirm=lambda email: click.confirm(
            f"Create the initial Super Admin account for {email}?", default=False
        ),
        echo=click.echo,
    )


def _create_super_admin_account(prompt_text, prompt_password, confirm, echo):
    _verify_super_admin_schema()

    if User.query.filter_by(role="super_admin").first():
        echo("Super Admin initialization has already been completed.")
        return
    initialization = db.session.get(SystemSetting, SUPER_ADMIN_INIT_KEY)
    if initialization is not None:
        echo("Super Admin initialization has already been completed.")
        return

    full_name = prompt_text("Full name").strip()
    if not full_name or len(full_name) > 120:
        raise click.ClickException("Full name must be between 1 and 120 characters.")

    username = prompt_text("Username").strip().lower()
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{3,40}", username):
        raise click.ClickException(
            "Username must be 3–40 characters using letters, numbers, dots, dashes, or underscores."
        )

    email = prompt_text("Super Admin email").strip().lower()
    if len(email) > 254:
        raise click.ClickException("Email address must be 254 characters or fewer.")
    try:
        email = validate_email(email, check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise click.ClickException("Enter a valid email address.") from exc

    if User.query.filter(
        or_(User.email == email, User.username == username)
    ).first():
        raise click.ClickException("That email or username is already registered.")

    password = prompt_password()
    if not 12 <= len(password) <= 128:
        raise click.ClickException("Password must be between 12 and 128 characters.")
    if not confirm(email):
        echo("Super Admin creation cancelled.")
        return

    if User.query.filter_by(role="super_admin").first():
        echo("Super Admin initialization has already been completed.")
        return

    db.session.add(SystemSetting(key=SUPER_ADMIN_INIT_KEY, value="complete"))
    user = User(
        email=email,
        username=username,
        full_name=full_name,
        role="super_admin",
        active=True,
    )
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if (
            User.query.filter_by(role="super_admin").first()
            or db.session.get(SystemSetting, SUPER_ADMIN_INIT_KEY)
        ):
            echo("Super Admin initialization has already been completed.")
            return
        if User.query.filter(
            or_(User.email == email, User.username == username)
        ).first():
            raise click.ClickException(
                "That email or username was registered during initialization."
            ) from exc
        raise

    db.session.expire_all()
    created_user = User.query.filter_by(email=email).one_or_none()
    if (
        created_user is None
        or created_user.role != "super_admin"
        or not created_user.active
        or created_user.password_hash == password
        or not created_user.check_password(password)
    ):
        raise click.ClickException(
            "The account was written but its verification failed; check the database before retrying."
        )
    echo("Super Admin created.")


def init_auth_app(app):
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Sign in to continue."
    login_manager.login_message_category = "error"
    app.register_blueprint(auth)
    app.config.setdefault("REMEMBER_COOKIE_HTTPONLY", True)
    app.config.setdefault("REMEMBER_COOKIE_SAMESITE", "Lax")
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
