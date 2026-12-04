import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from sign_language_recognition.session_pool import RecognitionSessionPool
from sign_language_recognition.web import APIServiceError


class FakeService:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def request_with_session(session_id):
    return SimpleNamespace(headers={"X-Session-ID": session_id})


class RecognitionSessionPoolTests(unittest.TestCase):
    def test_two_sessions_are_allowed(self):
        initial = FakeService()
        second = FakeService()
        pool = RecognitionSessionPool(
            lambda: second,
            initial,
            max_sessions=2,
        )

        self.assertIs(pool.resolve(request_with_session(str(uuid4()))), initial)
        self.assertIs(pool.resolve(request_with_session(str(uuid4()))), second)

    def test_session_reuses_its_service_and_rejects_another_when_full(self):
        initial = FakeService()
        pool = RecognitionSessionPool(lambda: FakeService(), initial, max_sessions=1)
        first_id = str(uuid4())

        self.assertIs(pool.resolve(request_with_session(first_id)), initial)
        self.assertIs(pool.resolve(request_with_session(first_id)), initial)
        with self.assertRaises(APIServiceError) as error:
            pool.resolve(request_with_session(str(uuid4())))
        self.assertEqual(error.exception.status_code, 429)
        self.assertIn("another camera session", error.exception.args[0].lower())

    def test_idle_session_is_closed_before_a_new_session_is_created(self):
        initial = FakeService()
        replacement = FakeService()
        pool = RecognitionSessionPool(
            lambda: replacement,
            initial,
            max_sessions=1,
            idle_timeout=10,
        )
        with patch("sign_language_recognition.session_pool.time.monotonic",
                   side_effect=[100, 111]):
            pool.resolve(request_with_session(str(uuid4())))
            result = pool.resolve(request_with_session(str(uuid4())))

        self.assertTrue(initial.closed)
        self.assertIs(result, replacement)

    def test_invalid_session_id_is_rejected(self):
        pool = RecognitionSessionPool(lambda: FakeService(), FakeService())
        with self.assertRaises(APIServiceError) as error:
            pool.resolve(request_with_session("not-a-uuid"))
        self.assertEqual(error.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
