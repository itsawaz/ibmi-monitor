"""Keeps the most-used screens warm in the query cache so the first click is instant.

It runs the same queries the UI sends, right after start-up and then periodically, but only while someone has
used the app in the last few minutes. An idle app does not poll the IBM i.
"""
import logging
import threading
import time

from .config import Settings
from .db import Db
from .routers import dashboard, ops

log = logging.getLogger("ibmi.warmup")


class Warmer:
    def __init__(self, db: Db, settings: Settings):
        self.db, self.s = db, settings
        self.last_request = time.monotonic()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def touch(self) -> None:
        self.last_request = time.monotonic()

    def start(self) -> None:
        if self.s.mock_mode or not self.s.warm_enabled:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="warmer")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _cheap(self):
        """Fast queries, refreshed every cycle. Arguments must match what the UI sends so the cache keys match."""
        db = self.db
        return [
            ("summary", lambda: dashboard.summary(db)),
            ("subsystems", lambda: dashboard.subsystems(db)),
            ("job queues", lambda: dashboard.job_queues(db)),
            ("jobs", lambda: ops.jobs(status="", subsystem="", user="", name="", job_type="", sort="cpu_time", limit=1000, db=db)),
            ("output queues", lambda: ops.outq_list(db)),
            ("schedule", lambda: ops.schedule(db)),
            ("pools", lambda: ops.pools(db)),
            ("disks", lambda: ops.disks(db)),
        ]

    def _heavy(self):
        db, s = self.db, self.s
        return [
            ("findings", lambda: ops.findings(db, s)),
            ("events", lambda: ops.events(hours=1, min_severity=0, message_id="", q="", job="", limit=500, db=db)),
        ]

    def _run(self, tasks) -> None:
        for name, fn in tasks:
            if self._stop.is_set():
                return
            try:
                fn()
            except Exception as exc:  # a failing query must never stop the warmer
                log.info("warm-up of %s failed: %s", name, exc)

    def _loop(self) -> None:
        cycle = 0
        while not self._stop.is_set():
            # idle for 5 minutes: stop polling the IBM i until the next request wakes us
            if cycle == 0 or time.monotonic() - self.last_request < 300:
                # the slow ones run in their own thread so they never delay the fast ones
                if cycle % 2 == 0:
                    threading.Thread(target=self._run, args=(self._heavy(),), daemon=True).start()
                self._run(self._cheap())
                cycle += 1
            self._stop.wait(self.s.warm_interval_seconds)
