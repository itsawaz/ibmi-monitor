"""Sign in, sign out and "who am I". Credentials are checked against the IBM i before a session is created."""
import logging
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..config import Settings, validate_table
from ..db import QueryError
from ..registry import DbRegistry
from ..session import Session, clear_cookie, read_session, set_cookie

log = logging.getLogger("ibmi.session")
router = APIRouter(prefix="/api/session", tags=["session"])

_USER_RE = re.compile(r"^[A-Za-z0-9#@$_]{1,10}$")
_attempts: dict[str, deque] = defaultdict(deque)
_attempts_lock = threading.Lock()


def _state(request: Request) -> tuple[Settings, DbRegistry]:
    return request.app.state.settings, request.app.state.registry


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?"))


def _throttle(request: Request, limit: int = 8, window: int = 300) -> None:
    """Best-effort brake on password guessing through this server (per process)."""
    ip, now = _client_ip(request), time.monotonic()
    with _attempts_lock:
        q = _attempts[ip]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(status_code=429, detail="Too many sign-in attempts. Wait a few minutes and try again.")
        q.append(now)


def ai_state(settings: Settings, sess: Session) -> tuple[bool, str | None]:
    if sess.gemini_key:
        return True, "own"
    if settings.gemini_api_key and settings.gemini_allow_server_key and sess.mode == "live":
        return True, "server"
    return False, None


def describe(settings: Settings, sess: Session | None) -> dict:
    base = {
        "allowed_hosts": [h.strip() for h in settings.allowed_hosts.split(",") if h.strip()],
        "demo_allowed": settings.allow_demo,
    }
    if not sess:
        return {"authenticated": False, **base}
    enabled, source = ai_state(settings, sess)
    return {
        "authenticated": True, "mode": sess.mode, "user": sess.user.upper() if sess.user else "demo",
        "host": sess.host, "pgmref_table": sess.pgmref, "ai_enabled": enabled, "ai_source": source, **base,
    }


@router.get("")
def whoami(request: Request):
    settings, _ = _state(request)
    return describe(settings, read_session(settings, request))


class LoginBody(BaseModel):
    host: str = Field(min_length=1, max_length=100)
    user: str = Field(min_length=1, max_length=10)
    password: str = Field(min_length=1, max_length=128)
    gemini_key: str = Field("", max_length=200)  # optional
    pgmref_table: str = Field("", max_length=60)  # optional LIBRARY.TABLE with DSPPGMREF output


def _clean_key(key: str) -> str:
    key = key.strip()
    if key and (len(key) < 20 or re.search(r"\s", key)):
        raise HTTPException(status_code=422, detail="That does not look like a Gemini API key. Leave it empty to skip.")
    return key


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response):
    settings, registry = _state(request)
    _throttle(request)
    allowed = {h.strip().lower() for h in settings.allowed_hosts.split(",") if h.strip()}
    host = body.host.strip().lower()
    if host not in allowed:
        raise HTTPException(status_code=422, detail=f"This server only signs in to: {', '.join(sorted(allowed))}")
    if not _USER_RE.match(body.user.strip()):
        raise HTTPException(status_code=422, detail="IBM i user names are 1 to 10 letters, digits, # @ $ or _")
    user = body.user.strip().upper()
    try:
        pgmref = validate_table(body.pgmref_table.strip()) if body.pgmref_table.strip() else ""
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    sess = Session(mode="live", host=host, user=user, password=body.password, gemini_key=_clean_key(body.gemini_key), pgmref=pgmref)
    db = registry.for_session(sess)
    try:
        db.query("login", "SELECT CURRENT_USER AS WHO FROM SYSIBM.SYSDUMMY1", [], ttl=0)
    except QueryError as exc:
        registry.drop(sess)
        text = str(exc).lower()
        log.info("sign-in failed for %s@%s: %s", user, host, str(exc)[:200])  # never log the password
        if any(w in text for w in ("refused", "timed out", "resolve", "unreachable", "failed to connect", "connection to mapepire")) and "auth" not in text:
            raise HTTPException(status_code=502, detail=f"Cannot reach {host}. Check the host and try again.")
        raise HTTPException(status_code=401, detail="Sign-in failed. Check your user name and password.")

    set_cookie(settings, request, response, sess)
    request.app.state.warmer.warm_now(db)
    return describe(settings, sess)


@router.post("/demo")
def demo(request: Request, response: Response):
    settings, _ = _state(request)
    if not settings.allow_demo:
        raise HTTPException(status_code=403, detail="Sample data mode is turned off on this server.")
    sess = Session(mode="demo")
    set_cookie(settings, request, response, sess)
    return describe(settings, sess)


class KeyBody(BaseModel):
    gemini_key: str = Field("", max_length=200)


@router.post("/gemini")
def set_gemini_key(body: KeyBody, request: Request, response: Response):
    """Add, replace or remove the optional Gemini key of the current session."""
    settings, _ = _state(request)
    sess = read_session(settings, request)
    if not sess:
        raise HTTPException(status_code=401, detail="Sign in required")
    sess.gemini_key = _clean_key(body.gemini_key)
    set_cookie(settings, request, response, sess)
    return describe(settings, sess)


class TableBody(BaseModel):
    table: str = Field("", max_length=60)


@router.post("/pgmref")
def choose_pgmref(body: TableBody, request: Request, response: Response):
    """Choose (or clear) the table with DSPPGMREF output used for "which programs use this"."""
    settings, _ = _state(request)
    sess = read_session(settings, request)
    if not sess:
        raise HTTPException(status_code=401, detail="Sign in required")
    try:
        sess.pgmref = validate_table(body.table.strip()) if body.table.strip() else ""
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    set_cookie(settings, request, response, sess)
    return describe(settings, sess)


@router.post("/logout")
def logout(request: Request, response: Response):
    settings, registry = _state(request)
    sess = read_session(settings, request)
    if sess:
        registry.drop(sess)
    clear_cookie(response)
    return describe(settings, None)
