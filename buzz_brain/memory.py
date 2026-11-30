"""Bounded, temporary sessions with per-request cancellation and context isolation."""

from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from uuid import uuid4

from .providers import Cancellation, Cancelled


@dataclass
class Session:
    touched: float
    turns: list = field(default_factory=list)
    active: tuple | None = None
    cancelled: list = field(default_factory=list)


class Sessions:
    def __init__(self, capacity=32, ttl_seconds=3600):
        self.capacity = capacity
        self.ttl_seconds = ttl_seconds
        self._sessions = {}
        self._lock = Lock()

    def create(self):
        with self._lock:
            now = monotonic()
            self._sessions = {
                key: value for key, value in self._sessions.items()
                if value.active or now - value.touched < self.ttl_seconds
            }
            if len(self._sessions) >= self.capacity:
                # Keep other open browser tabs usable while reclaiming the oldest idle session.
                idle = [key for key, value in self._sessions.items() if value.active is None]
                if not idle:
                    raise OverflowError("All sessions are busy.")
                oldest = min(idle, key=lambda key: self._sessions[key].touched)
                del self._sessions[oldest]
            session_id = uuid4().hex
            self._sessions[session_id] = Session(now)
            return session_id

    def _get(self, session_id):
        session = self._sessions[session_id]
        now = monotonic()
        if session.active is None and now - session.touched >= self.ttl_seconds:
            del self._sessions[session_id]
            raise KeyError(session_id)
        session.touched = now
        return session

    def begin(self, session_id, request_id, scope, limit):
        with self._lock:
            session = self._get(session_id)
            if request_id in session.cancelled:
                raise Cancelled()
            previous = session.active
            cancellation = Cancellation()
            session.active = (request_id, cancellation)
            session.turns = session.turns[-limit:] if limit else []
            turns = [turn.copy() for turn in session.turns if turn["scope"] == scope]
        if previous:
            previous[1].cancel()
        return cancellation, turns

    def finish(self, session_id, cancellation, turn=None, limit=0):
        with self._lock:
            session = self._sessions.get(session_id)
            if not session or session.active is None or session.active[1] is not cancellation:
                raise Cancelled()
            session.active = None
            if turn is not None and limit and not cancellation.event.is_set():
                session.turns = [*session.turns, turn][-limit:]
            session.touched = monotonic()
        cancellation.check()

    def cancel(self, session_id, request_id):
        with self._lock:
            session = self._get(session_id)
            session.cancelled = [*session.cancelled, request_id][-32:]
            active = session.active
            if active and active[0] == request_id:
                session.active = None
        if active and active[0] == request_id:
            active[1].cancel()
            return True
        return False

    def reset(self, session_id, *, close=False):
        with self._lock:
            session = self._get(session_id)
            active = session.active
            session.active = None
            session.turns.clear()
            if active:
                session.cancelled = [*session.cancelled, active[0]][-32:]
            if close:
                del self._sessions[session_id]
        if active:
            active[1].cancel()

    def inspect(self, session_id):
        with self._lock:
            session = self._get(session_id)
            return {
                "turns": [{key: value for key, value in turn.items() if key != "scope"} for turn in session.turns],
                "busy": session.active is not None,
            }
