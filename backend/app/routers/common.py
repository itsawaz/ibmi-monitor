from typing import Any, Callable

from fastapi import HTTPException

from ..db import Db, QueryError


def like(value: str) -> str:
    """User text -> LIKE pattern (`*` is the wildcard, everything else literal). Use with ESCAPE '\\'."""
    v = value.strip().upper().replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%")
    return v.replace("*", "%")


def run(db: Db, key: str, sql: str, params: list[Any] | None = None, limit: int | None = None, ttl: int | None = None):
    """Run a query for an endpoint. Authority problems become 403, everything else 502."""
    try:
        return db.query(key, sql, params or [], limit=limit, ttl=ttl)
    except QueryError as exc:
        msg = str(exc)
        if "SQL0443" in msg or "SQL0551" in msg or "CPF9802" in msg:
            raise HTTPException(
                status_code=403,
                detail="Not authorized by IBM i for this information. The profile needs *JOBCTL (job logs, "
                       "other users' jobs) or authority to the object. " + msg,
            )
        raise HTTPException(status_code=502, detail=msg)


def opt(db: Db, key: str, sql: str, params: list[Any] | None, warnings: list[str], limit: int | None = None,
        ttl: int | None = None) -> list[dict]:
    """Optional section: a failure becomes a warning instead of failing the request."""
    try:
        return db.query(key, sql, params or [], limit=limit, ttl=ttl)
    except QueryError as exc:
        warnings.append(str(exc))
        return []


def first(rows: list[dict]) -> dict | None:
    return rows[0] if rows else None
