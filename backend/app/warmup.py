"""Keeps each signed-in user's most-used screens warm in their query cache so the first click is instant.

It runs the same queries the UI sends, right after sign-in and then periodically, but only for users who made a
request in the last few minutes. An idle app does not poll the IBM i.
"""
import logging
import threading

from .config import Settings
from .db import Db
from .registry import DbRegistry
from .routers import dashboard, ops

log = logging.getLogger("ibmi.warmup")


def _cheap(db: Db):
    """Fast queries. Arguments must match what the UI sends so the cache keys match."""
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


def _heavy(db: Db):
    return [
        ("findings", lambda: ops.findings(db, db.s)),
        ("events", lambda: ops.events(hours=1, min_severity=0, message_id="", q="", job="", limit=500, db=db)),
    ]


def _run(tasks) -> None:
    for name, fn in tasks:
        try:
            fn()
        except Exception as exc:  # a failing query must never stop the warmer
            log.info("warm-up of %s failed: %s", name, exc)


class Warmer:
    def __init__(self, registry: DbRegistry, settings: Settings):
        self.registry, self.s = registry, settings
        self._stop = threading.Event()

    def warm_now(self, db: Db) -> None:
        """Warm one user's screens in the background, for example right after sign-in."""
        if db.s.mock_mode or not self.s.warm_enabled:
            return
        threading.Thread(target=_run, args=(_heavy(db),), daemon=True).start()
        threading.Thread(target=_run, args=(_cheap(db),), daemon=True).start()

    def start(self) -> None:
        if not self.s.warm_enabled:
            return
        threading.Thread(target=self._loop, daemon=True, name="warmer").start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        cycle = 0
        while not self._stop.wait(self.s.warm_interval_seconds):
            for db in self.registry.active(300):  # only users active in the last 5 minutes
                if cycle % 2 == 0:
                    threading.Thread(target=_run, args=(_heavy(db),), daemon=True).start()
                _run(_cheap(db))
            cycle += 1
