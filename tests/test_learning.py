import unittest

from sign_language_recognition.extensions import db
from sign_language_recognition.learning import seed_initial_content
from sign_language_recognition.models import (
    Lesson,
    LessonCompletion,
    Quiz,
    QuizQuestion,
    User,
)
from sign_language_recognition.web import create_app


class FakeService:
    classifier = object()

    def close(self):
        pass


def register(client, username, email):
    return client.post("/register", data={
        "full_name": username.title(),
        "username": username,
        "email": email,
        "password": "a-long-test-password",
        "confirm_password": "a-long-test-password",
    })


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(FakeService(), database_url="sqlite://")
        self.app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            SECRET_KEY="learning-test-secret",
        )
        with self.app.app_context():
            db.create_all()
            seed_initial_content()
            self.quiz = Quiz.query.filter_by(
                title="FSL Alphabet Recognition"
            ).one()
            self.question = QuizQuestion.query.filter_by(
                quiz_id=self.quiz.id
            ).first()
            self.quiz_id = self.quiz.id
            self.question_id = self.question.id
            self.correct_answer = self.question.correct_answer
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_quiz_detail_does_not_disclose_correct_answer(self):
        response = self.client.get(f"/api/quizzes/{self.quiz_id}")
        self.assertEqual(response.status_code, 200)
        question = response.json["questions"][0]
        self.assertIn("options", question)
        self.assertNotIn("correct_answer", question)
        self.assertNotIn("explanation", question)

    def test_quiz_attempts_are_saved_per_account(self):
        register(self.client, "learner1", "learner1@example.com")
        response = self.client.post(
            f"/api/quizzes/{self.quiz_id}/attempts",
            json={"answers": {str(self.question_id): self.correct_answer}},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["correct_count"], 1)

        self.client.post("/logout")
        register(self.client, "learner2", "learner2@example.com")
        progress = self.client.get("/api/learning/progress")
        self.assertEqual(progress.status_code, 200)
        self.assertEqual(progress.json["quizzes_taken"], 0)

        with self.app.app_context():
            self.assertEqual(User.query.count(), 2)

    def test_invalid_quiz_answer_is_rejected(self):
        register(self.client, "learner3", "learner3@example.com")
        response = self.client.post(
            f"/api/quizzes/{self.quiz_id}/attempts",
            json={"answers": {str(self.question_id): "not-an-option"}},
        )
        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_progress_is_denied_as_json(self):
        response = self.client.get("/api/learning/progress")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json, {"error": "Authentication required."})

    def test_lesson_completion_is_idempotent(self):
        register(self.client, "learner4", "learner4@example.com")
        with self.app.app_context():
            lesson_id = Lesson.query.first().id

        first = self.client.post(f"/api/learning/lessons/{lesson_id}/complete")
        second = self.client.post(f"/api/learning/lessons/{lesson_id}/complete")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        with self.app.app_context():
            self.assertEqual(LessonCompletion.query.count(), 1)

    def test_regular_admin_cannot_manage_another_admin(self):
        register(self.client, "manager", "manager@example.com")
        with self.app.app_context():
            manager = User.query.filter_by(username="manager").one()
            manager.role = "admin"
            target = User(
                full_name="Target Admin",
                username="targetadmin",
                email="targetadmin@example.com",
                role="super_admin",
            )
            target.set_password("a-long-test-password")
            db.session.add(target)
            db.session.commit()
            target_id = target.id

        response = self.client.put(
            f"/api/admin/users/{target_id}",
            json={"active": False},
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn("Super Admin", response.json["error"])

    def test_regular_admin_cannot_assign_super_admin_role(self):
        register(self.client, "manager2", "manager2@example.com")
        with self.app.app_context():
            User.query.filter_by(username="manager2").one().role = "admin"
            target = User(
                full_name="Target Learner",
                username="targetlearner",
                email="targetlearner@example.com",
                role="user",
            )
            target.set_password("a-long-test-password")
            db.session.add(target)
            db.session.commit()
            target_id = target.id

        response = self.client.put(
            f"/api/admin/users/{target_id}",
            json={"role": "super_admin"},
        )
        self.assertEqual(response.status_code, 403)
        with self.app.app_context():
            self.assertEqual(db.session.get(User, target_id).role, "user")

    def test_super_admin_can_assign_an_administrator_role(self):
        register(self.client, "rootadmin", "rootadmin@example.com")
        with self.app.app_context():
            User.query.filter_by(username="rootadmin").one().role = "super_admin"
            target = User(
                full_name="Target Editor",
                username="targeteditor",
                email="targeteditor@example.com",
                role="user",
            )
            target.set_password("a-long-test-password")
            db.session.add(target)
            db.session.commit()
            target_id = target.id

        response = self.client.put(
            f"/api/admin/users/{target_id}",
            json={"role": "admin"},
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.session.get(User, target_id).role, "admin")

    def test_non_admin_gets_json_forbidden_response(self):
        register(self.client, "learner5", "learner5@example.com")
        response = self.client.get("/api/admin/summary")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json,
            {"error": "Administrator access required."},
        )

    def test_admin_lesson_creation_validates_publish_flag_and_media_urls(self):
        register(self.client, "editor", "editor@example.com")
        with self.app.app_context():
            User.query.filter_by(username="editor").one().role = "admin"
            category_id = self.quiz.category_id
            db.session.commit()

        payload = {
            "category_id": category_id,
            "title": "New alphabet lesson",
            "description": "Review a reference handshape.",
            "instructions": "Compare the handshape to the guide.",
            "published": "false",
        }
        response = self.client.post("/api/admin/lessons", json=payload)
        self.assertEqual(response.status_code, 400)

        payload["published"] = True
        payload["image_url"] = "javascript:alert(1)"
        response = self.client.post("/api/admin/lessons", json=payload)
        self.assertEqual(response.status_code, 400)

        payload["image_url"] = "/static/guide/A.jpg"
        response = self.client.post("/api/admin/lessons", json=payload)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json["published"])


if __name__ == "__main__":
    unittest.main()
