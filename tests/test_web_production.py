import unittest

from sign_language_recognition.web import create_app


class FakeService:
    classifier = object()

    def status(self):
        return {"model_ready": True}

    def process_jpeg(self, _data):
        return {"letter": "A"}

    def start_collection(self, letter):
        return {"letter": letter}

    def cancel_collection(self):
        return {"active": False}

    def action(self, action):
        return {"action": action}

    def train(self):
        return {"model_ready": True}


class ProductionWebTests(unittest.TestCase):
    def setUp(self):
        self.service = FakeService()
        self.origin = "https://signwise.example"

    def make_client(self, **options):
        app = create_app(self.service, **options)
        app.testing = True
        return app.test_client()

    def test_health_endpoint_reports_model_readiness(self):
        response = self.make_client().get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok", "model_ready": True})

    def test_cors_allows_only_configured_origin(self):
        client = self.make_client(allowed_origin=self.origin)
        allowed = client.get(
            "/api/status",
            headers={"Origin": self.origin},
        )
        denied = client.get(
            "/api/status",
            headers={"Origin": "https://other.example"},
        )
        self.assertEqual(
            allowed.headers["Access-Control-Allow-Origin"],
            self.origin,
        )
        self.assertNotIn("Access-Control-Allow-Origin", denied.headers)

    def test_production_can_disable_collection_and_training(self):
        client = self.make_client(enable_training=False)
        for path, payload in (
            ("/api/collect", {"letter": "A"}),
            ("/api/collect/cancel", None),
            ("/api/train", None),
        ):
            with self.subTest(path=path):
                response = client.post(path, json=payload)
                self.assertEqual(response.status_code, 403)

    def test_training_api_requires_configured_token(self):
        client = self.make_client(
            enable_training=True,
            training_token="test-only-token",
        )
        denied = client.post("/api/train")
        allowed = client.post(
            "/api/train",
            headers={"Authorization": "Bearer test-only-token"},
        )
        self.assertEqual(denied.status_code, 401)
        self.assertEqual(allowed.status_code, 200)


if __name__ == "__main__":
    unittest.main()
