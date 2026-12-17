"""Read-only access layer for IBM i (Db2 for i).

Three layers keep the app read-only:
1. The IBM i user profile should only have *USE authority (the real control).
2. The connection is opened read-only (ODBC access mode / JDBC property `access=read only`).
3. Every statement must pass `assert_read_only` before it is sent.

Two transports are supported, chosen with DB_BACKEND: `odbc` (pyodbc + IBM i Access driver)
and `mapepire` (websocket client, no driver install).
"""
import logging
import threading
import time
from datetime import date, datetime, time as dtime
from decimal import Decimal
from typing import Any, Sequence
import re

from fastapi import Request

from .config import Settings
from . import mock


log = logging.getLogger("ibmi.db")


class ReadOnlyViolation(Exception):
    pass


class QueryError(Exception):
    pass


class _SqlError(RuntimeError):
    """Server executed the request but reported an SQL error."""


_COMMENT_RE = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_STRING_RE = re.compile(r"'(?:[^']|'')*'")
_FORBIDDEN_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|"
    r"CALL|LOCK|RENAME|REFRESH|EXECUTE|PREPARE|DECLARE|COMMIT|ROLLBACK)\b",
    re.I,
)


def assert_read_only(sql: str) -> None:
    cleaned = _STRING_RE.sub("''", _COMMENT_RE.sub(" ", sql)).strip()
    if ";" in cleaned.rstrip(";"):
        raise ReadOnlyViolation("Multiple statements are not allowed")
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.I):
        raise ReadOnlyViolation("Only SELECT/WITH statements are allowed")
    m = _FORBIDDEN_RE.search(cleaned)
    if m:
        raise ReadOnlyViolation(f"Keyword not allowed: {m.group(1).upper()}")


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return value.rstrip()  # CHAR columns are blank padded
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date, dtime)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None
    if isinstance(value, dict) and "blob_url" in value:
        return None  # Mapepire returns binary columns as blob references
    return value


class Db:
    def __init__(self, settings: Settings):
        self.s = settings
        # key -> (fresh until, usable-as-stale until, rows)
        self._cache: dict[tuple, tuple[float, float, list[dict]]] = {}
        self._lock = threading.Lock()
        self._refreshing: set[tuple] = set()
        self.last_used = time.monotonic()
        self._mp_cond = threading.Condition()
        self._mp_idle: list = []
        self._mp_count = 0

    # ---- transports: each returns (lower-case column names, list of row dicts)

    def _conn_str(self) -> str:
        s = self.s
        if s.odbc_connection_string:
            return s.odbc_connection_string
        return (
            f"DRIVER={{{s.odbc_driver}}};SYSTEM={s.ibmi_host};"
            f"UID={s.ibmi_user};PWD={s.ibmi_password};"
        )

    def _run_odbc(self, sql: str, params: Sequence[Any], limit: int) -> list[dict]:
        import pyodbc  # imported lazily so other modes work without the driver

        conn = pyodbc.connect(
            self._conn_str(),
            readonly=True,
            autocommit=True,
            timeout=self.s.query_timeout_seconds,
        )
        try:
            conn.timeout = self.s.query_timeout_seconds
            cur = conn.cursor()
            cur.execute(sql, list(params))
            cols = [c[0].lower() for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
        finally:
            conn.close()

    def _mapepire_job(self):
        from mapepire_python import SQLJob  # imported lazily

        s = self.s
        creds = {
            "host": s.ibmi_host,
            "port": s.mapepire_port,
            "user": s.ibmi_user,
            "password": s.ibmi_password,
            "ignoreUnauthorized": s.mapepire_ignore_unauthorized,
        }
        if s.mapepire_ca_path:
            creds["ca"] = open(s.mapepire_ca_path, "rb").read()
        job = SQLJob(creds, options={"access": "read only"})
        job.connect(creds)
        return job

    def _mp_acquire(self):
        """Take an idle connection, open a new one while under the pool size, or wait for one."""
        with self._mp_cond:
            while True:
                if self._mp_idle:
                    return self._mp_idle.pop()
                if self._mp_count < max(1, self.s.mapepire_pool_size):
                    self._mp_count += 1
                    break
                self._mp_cond.wait(timeout=60)
        try:
            return self._mapepire_job()
        except Exception:
            with self._mp_cond:
                self._mp_count -= 1
                self._mp_cond.notify()
            raise

    def _mp_release(self, job, broken: bool = False):
        if broken:
            try:
                job.close()
            except Exception:
                pass
        with self._mp_cond:
            if broken:
                self._mp_count -= 1
            else:
                self._mp_idle.append(job)
            self._mp_cond.notify()

    def _run_mapepire(self, sql: str, params: Sequence[Any], limit: int) -> list[dict]:
        for attempt in (1, 2):  # a dead connection is replaced once
            job = self._mp_acquire()
            try:
                res = job.query_and_run(
                    sql, opts={"parameters": list(params)} if params else None, rows_to_fetch=limit,
                )
                # Newer mapepire-python returns a QueryResult object, older ones a dict.
                get = res.get if isinstance(res, dict) else lambda k, d=None: getattr(res, k, d)
                if not get("success", False):
                    state = get("sql_state", "")
                    err = _SqlError(f"{get('error') or 'query failed'} (SQLSTATE {state})")
                    self._mp_release(job)  # the connection is fine, the statement was rejected
                    raise err
                rows = [{k.lower(): v for k, v in r.items()} for r in (get("data") or [])]
                self._mp_release(job)
                return rows
            except _SqlError:
                raise
            except Exception:
                self._mp_release(job, broken=True)
                if attempt == 2:
                    raise
        return []

    def query(
        self,
        key: str,
        sql: str,
        params: Sequence[Any] = (),
        *,
        limit: int | None = None,
        ttl: int | None = None,
    ) -> list[dict]:
        """Run a read-only query. `key` names the query (used by mock mode)."""
        if self.s.mock_mode:
            return mock.rows(key, list(params))

        assert_read_only(sql)
        limit = min(limit or self.s.max_rows, self.s.max_rows)
        full_sql = f"{sql.rstrip().rstrip(';')} FETCH FIRST {int(limit)} ROWS ONLY"

        ttl = self.s.cache_ttl_seconds if ttl is None else ttl
        ck = (full_sql, tuple(params))
        if ttl > 0:
            now = time.monotonic()
            with self._lock:
                hit = self._cache.get(ck)
            if hit:
                if hit[0] > now:
                    return [dict(r) for r in hit[2]]
                if hit[1] > now:  # stale but usable: answer now, refresh in the background
                    self._refresh_async(ck, full_sql, params, limit, ttl)
                    return [dict(r) for r in hit[2]]

        rows = self._fetch(key, full_sql, params, limit)
        self._store(ck, ttl, rows)
        return [dict(r) for r in rows]

    def _fetch(self, key: str, full_sql: str, params: Sequence[Any], limit: int) -> list[dict]:
        runner = self._run_mapepire if self.s.db_backend == "mapepire" else self._run_odbc
        try:
            return [{c: _clean(v) for c, v in r.items()} for r in runner(full_sql, params, int(limit))]
        except Exception as exc:  # driver, network and server errors
            raise QueryError(f"{key}: {exc}") from exc

    def _store(self, ck: tuple, ttl: int, rows: list[dict]) -> None:
        if ttl <= 0:
            return
        now = time.monotonic()
        # Only results meant to live a while (ttl >= 10 s) are served stale. Live views (job log) never are.
        stale = ttl + self.s.stale_seconds if ttl >= 10 else ttl
        with self._lock:
            self._cache[ck] = (now + ttl, now + stale, rows)
            if len(self._cache) > 600:  # keep memory bounded: drop the oldest entries
                for k in sorted(self._cache, key=lambda k: self._cache[k][1])[:100]:
                    self._cache.pop(k, None)

    def _refresh_async(self, ck: tuple, full_sql: str, params: Sequence[Any], limit: int, ttl: int) -> None:
        with self._lock:
            if ck in self._refreshing:
                return
            self._refreshing.add(ck)

        def work():
            try:
                self._store(ck, ttl, self._fetch("refresh", full_sql, params, limit))
            except Exception as exc:
                log.debug("background refresh failed: %s", exc)
            finally:
                with self._lock:
                    self._refreshing.discard(ck)

        threading.Thread(target=work, daemon=True, name="db-refresh").start()


    def close(self) -> None:
        """Close pooled connections (when a user signs out or has been idle)."""
        with self._mp_cond:
            idle, self._mp_idle = self._mp_idle, []
            self._mp_count -= len(idle)
        for job in idle:
            try:
                job.close()
            except Exception:
                pass


_provider = None


def set_db_provider(fn) -> None:
    global _provider
    _provider = fn


def get_db(request: Request) -> Db:
    """The Db of the signed-in user. Raises 401 when nobody is signed in."""
    return _provider(request)


def get_session_settings(request: Request) -> Settings:
    """Settings for the signed-in user (their program reference table, for example)."""
    return get_db(request).s
