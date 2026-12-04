import time
from threading import RLock
from uuid import UUID

from .web import APIServiceError


class RecognitionSessionPool:
    def __init__(self, service_factory, first_service, max_sessions=1,
                 idle_timeout=900):
        self._service_factory = service_factory
        self._max_sessions = max_sessions
        self._idle_timeout = idle_timeout
        self._lock = RLock()
        self._services = {}
        self._first_service = first_service

    def resolve(self, request):
        session_id = request.headers.get("X-Session-ID", "")
        try:
            if str(UUID(session_id)) != session_id.lower():
                raise ValueError
        except (ValueError, AttributeError) as exc:
            raise APIServiceError("A valid X-Session-ID is required.", 400) from exc

        now = time.monotonic()
        with self._lock:
            expired = [
                key for key, (_service, last_seen) in self._services.items()
                if now - last_seen > self._idle_timeout
            ]
            for key in expired:
                session, _last_seen = self._services.pop(key)
                session.close()

            active = self._services.get(session_id)
            if active:
                self._services[session_id] = (active[0], now)
                return active[0]
            if len(self._services) >= self._max_sessions:
                raise APIServiceError(
                    "Another camera session is using this server. "
                    "Stop it in the other browser tab or wait 15 minutes "
                    "before starting another camera.", 429
                )

            session = self._first_service
            if session is None:
                session = self._service_factory()
            self._first_service = None
            self._services[session_id] = (session, now)
            return session
