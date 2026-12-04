import unittest
from unittest.mock import patch

from sign_language_recognition.extensions import db
from sign_language_recognition.models import User
from sign_language_recognition.web import create_app
from create_super_admin import main as create_super_admin_main


class FakeService:
    classifier = object()

    def close(self):
        pass


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(FakeService(), database_url="sqlite://")
        self.app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            SECRET_KEY="test-secret",
        )
        with self.app.app_context():
            db.create_all()
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_registration_hashes_password_and_creates_regular_user(self):
        response = self.client.post(
            "/register",
            data={
                "full_name": "Test Learner",
                "username": "Learner_1",
                "email": "LEARNER@example.com",
                "password": "a-long-test-password",
                "confirm_password": "a-long-test-password",
                "role": "super_admin",
            },
        )
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            user = db.session.execute(
                db.select(User).where(User.email == "learner@example.com")
            ).scalar_one()
            self.assertEqual(user.role, "user")
            self.assertNotEqual(user.password_hash, "a-long-test-password")
            self.assertTrue(user.check_password("a-long-test-password"))

    def test_inactive_accounts_cannot_sign_in(self):
        with self.app.app_context():
            user = User(
                full_name="Inactive Learner",
                username="inactive",
                email="inactive@example.com",
                active=False,
            )
            user.set_password("a-long-test-password")
            db.session.add(user)
            db.session.commit()

        response = self.client.post(
            "/login",
            data={"identity": "inactive", "password": "a-long-test-password"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertIn(b"sign-in details were not accepted", response.data.lower())

    def test_registration_requires_csrf_token(self):
        self.app.config["WTF_CSRF_ENABLED"] = True
        response = self.client.post("/register", data={})
        self.assertEqual(response.status_code, 400)

    def test_password_change_requires_current_password_and_updates_hash(self):
        self.client.post(
            "/register",
            data={
                "full_name": "Test Learner",
                "username": "password_user",
                "email": "password@example.com",
                "password": "a-long-test-password",
                "confirm_password": "a-long-test-password",
            },
        )
        response = self.client.post(
            "/change-password",
            data={
                "current_password": "incorrect-current-password",
                "new_password": "a-different-long-password",
                "confirm_password": "a-different-long-password",
            },
        )
        self.assertEqual(response.status_code, 400)
        with self.app.app_context():
            user = User.query.filter_by(username="password_user").one()
            self.assertTrue(user.check_password("a-long-test-password"))

        response = self.client.post(
            "/change-password",
            data={
                "current_password": "a-long-test-password",
                "new_password": "a-different-long-password",
                "confirm_password": "a-different-long-password",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.client.post("/logout")
        old_password_response = self.client.post(
            "/login",
            data={"identity": "password_user", "password": "a-long-test-password"},
        )
        new_password_response = self.client.post(
            "/login",
            data={"identity": "password_user", "password": "a-different-long-password"},
        )
        self.assertEqual(old_password_response.status_code, 401)
        self.assertEqual(new_password_response.status_code, 302)

    def test_super_admin_creation_requires_current_database_migrations(self):
        result = self.app.test_cli_runner().invoke(
            args=["auth", "create-super-admin"],
        )
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("migrations are not up to date", result.output)

    def test_standalone_setup_refuses_local_database_urls(self):
        urls = (
            None,
            "sqlite:///signwise.db",
            "postgresql://user:pass@dpg-example/database",
        )
        for database_url in urls:
            with self.subTest(database_url=database_url):
                environment = (
                    {"DATABASE_URL": database_url}
                    if database_url is not None
                    else {}
                )
                with patch.dict("os.environ", environment, clear=True), patch(
                    "sys.stdin.isatty", return_value=True
                ):
                    self.assertEqual(create_super_admin_main(), 2)

    def test_super_admin_creation_rejects_invalid_email_and_can_be_cancelled(self):
        runner = self.app.test_cli_runner()
        with self.app.app_context():
            db.drop_all()
        migration = runner.invoke(args=["db", "upgrade"])
        self.assertEqual(migration.exit_code, 0, migration.output)

        invalid_email = runner.invoke(
            args=["auth", "create-super-admin"],
            input="Admin One\nadmin_one\nnot-an-email\n",
        )
        self.assertNotEqual(invalid_email.exit_code, 0)
        self.assertIn("valid email", invalid_email.output)

        password = "a-secure-super-admin-password"
        cancelled = runner.invoke(
            args=["auth", "create-super-admin"],
            input=(
                "Admin One\n"
                "admin_one\n"
                "admin@example.com\n"
                f"{password}\n"
                f"{password}\n"
                "n\n"
            ),
        )
        self.assertEqual(cancelled.exit_code, 0, cancelled.output)
        self.assertIn("cancelled", cancelled.output.lower())
        with self.app.app_context():
            self.assertEqual(User.query.count(), 0)

    def test_super_admin_creation_validates_and_persists_confirmed_account(self):
        password = "a-secure-super-admin-password"
        runner = self.app.test_cli_runner()
        with self.app.app_context():
            db.drop_all()
        migration = runner.invoke(args=["db", "upgrade"])
        self.assertEqual(migration.exit_code, 0, migration.output)

        result = runner.invoke(
            args=["auth", "create-super-admin"],
            input=(
                "Admin One\n"
                "admin_one\n"
                "admin@example.com\n"
                f"{password}\n"
                f"{password}\n"
                "y\n"
            ),
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Super Admin created.", result.output)
        self.assertNotIn(password, result.output)
        with self.app.app_context():
            user = User.query.filter_by(email="admin@example.com").one()
            self.assertEqual(user.full_name, "Admin One")
            self.assertEqual(user.username, "admin_one")
            self.assertEqual(user.role, "super_admin")
            self.assertTrue(user.active)
            self.assertNotEqual(user.password_hash, password)
            self.assertTrue(user.check_password(password))

        repeated = runner.invoke(args=["auth", "create-super-admin"])
        self.assertEqual(repeated.exit_code, 0)
        self.assertIn("already been completed", repeated.output)

    def test_super_admin_login_redirects_to_admin_dashboard(self):
        with self.app.app_context():
            user = User(
                full_name="Admin One",
                username="admin_one",
                email="admin@example.com",
                role="super_admin",
                active=True,
            )
            user.set_password("a-secure-super-admin-password")
            db.session.add(user)
            db.session.commit()

        response = self.client.post(
            "/login",
            data={
                "identity": "admin_one",
                "password": "a-secure-super-admin-password",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/platform#admin-panel")


if __name__ == "__main__":
    unittest.main()
