import os
import sys
from getpass import getpass
from urllib.parse import urlsplit

import click

from sign_language_recognition.auth import _create_super_admin_account


def _is_external_postgres_url(value):
    if not value:
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (
        parsed.scheme in {"postgres", "postgresql", "postgresql+psycopg"}
        and parsed.hostname is not None
        and "." in parsed.hostname
        and not parsed.hostname.endswith(".internal")
    )


def _read_password():
    password = getpass("Password (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        raise click.ClickException("Passwords do not match.")
    return password


def _confirm_creation(email):
    answer = input(
        f"Create the initial Super Admin account for {email}? [y/N]: "
    ).strip().lower()
    return answer in {"y", "yes"}


def main():
    database_url = os.getenv("DATABASE_URL")
    if not _is_external_postgres_url(database_url):
        print(
            "Set DATABASE_URL to the Render External PostgreSQL URL before running "
            "this command. SQLite and Render internal URLs are not accepted.",
            file=sys.stderr,
        )
        return 2
    if not sys.stdin.isatty():
        print("Run this command from an interactive terminal.", file=sys.stderr)
        return 2

    from sign_language_recognition.production import app

    try:
        with app.app_context():
            _create_super_admin_account(
                prompt_text=lambda label: input(f"{label}: "),
                prompt_password=_read_password,
                confirm=_confirm_creation,
                echo=print,
            )
    except click.ClickException as exc:
        print(f"Error: {exc.format_message()}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
