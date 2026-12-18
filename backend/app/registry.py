"""One Db (connection pool and result cache) per signed-in identity.

Caches must never be shared between users, so each credential set gets its own Db. Idle ones are closed.
"""
import hashlib
import threading
import time
from collections import OrderedDict

from fastapi import HTTPException, Request

from .config import Settings
from .db import Db
from .session import Session, read_session

MAX_DBS = 24
IDLE_SECONDS = 1800


class DbRegistry:
    def __init__(self, base: Settings):
        self.base = base
        self._dbs: OrderedDict[str, Db] = OrderedDict()
        self._lock = threading.Lock()

    def _settings_for(self, sess: Session) -> Settings:
        if sess.mode == "demo":
            return self.base.model_copy(update={"mock_mode": True, "pgmref_table": "DEMO.PGMREF"})
        return self.base.model_copy(update={
            "mock_mode": False, "db_backend": "mapepire", "ibmi_host": sess.host,
            "ibmi_user": sess.user, "ibmi_password": sess.password,
            "pgmref_table": sess.pgmref,
        })

    @staticmethod
    def key(sess: Session) -> str:
        raw = "|".join([sess.mode, sess.host, sess.user, sess.password, sess.pgmref])
        return hashlib.sha256(raw.encode()).hexdigest()

    def for_session(self, sess: Session) -> Db:
        k = self.key(sess)
        with self._lock:
            db = self._dbs.get(k)
            if db is None:
                db = Db(self._settings_for(sess))
                self._dbs[k] = db
            db.last_used = time.monotonic()
            self._dbs.move_to_end(k)
            self._evict()
            return db

    def _evict(self) -> None:
        now = time.monotonic()
        for k in [k for k, d in self._dbs.items() if now - d.last_used > IDLE_SECONDS]:
            self._dbs.pop(k).close()
        while len(self._dbs) > MAX_DBS:
            self._dbs.popitem(last=False)[1].close()

    def drop(self, sess: Session) -> None:
        with self._lock:
            db = self._dbs.pop(self.key(sess), None)
        if db:
            db.close()

    def active(self, within: float = 300) -> list[Db]:
        now = time.monotonic()
        with self._lock:
            return [d for d in self._dbs.values() if now - d.last_used < within and not d.s.mock_mode]

    def provider(self, request: Request) -> Db:
        sess = read_session(self.base, request)
        if not sess:
            raise HTTPException(status_code=401, detail="Sign in required")
        return self.for_session(sess)
