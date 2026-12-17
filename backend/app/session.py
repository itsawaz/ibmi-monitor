"""Per-user sign-in state kept in an encrypted cookie.

The cookie holds the user's IBM i credentials (and optional Gemini key), encrypted with APP_SECRET, so no server
memory is needed and it works on serverless hosts. It is httpOnly, SameSite=Lax and Secure on https.
Nothing is written to disk and credentials are never logged or returned to the browser.
"""
import base64
import hashlib
import json
import logging
import os
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Request, Response

from .config import Settings

log = logging.getLogger("ibmi.session")
COOKIE = "ibmi_session"
_SECRET_FILE = Path(__file__).resolve().parent.parent / ".session_secret"


@dataclass
class Session:
    mode: str  # "live" or "demo"
    host: str = ""
    user: str = ""
    password: str = ""
    gemini_key: str = ""
    pgmref: str = ""  # LIBRARY.TABLE with DSPPGMREF output for this user


def _fernet(settings: Settings) -> Fernet:
    secret = settings.app_secret or os.environ.get("APP_SECRET", "")
    if not secret:
        # Local use: create a random secret once and keep it, so sign-in survives restarts.
        try:
            if _SECRET_FILE.exists():
                secret = _SECRET_FILE.read_text().strip()
            else:
                secret = secrets.token_urlsafe(48)
                _SECRET_FILE.write_text(secret)
                _SECRET_FILE.chmod(0o600)
        except OSError:
            secret = _EPHEMERAL  # read-only file system (serverless): valid for this process only
            log.warning("APP_SECRET is not set, so sign-in will not survive restarts. Set APP_SECRET on deployments.")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(key)


_EPHEMERAL = secrets.token_urlsafe(48)


def seal(settings: Settings, sess: Session) -> str:
    return _fernet(settings).encrypt(json.dumps(asdict(sess)).encode()).decode()


def unseal(settings: Settings, token: str) -> Session | None:
    try:
        raw = _fernet(settings).decrypt(token.encode(), ttl=settings.session_hours * 3600)
        data = json.loads(raw)
        return Session(**{k: str(v) for k, v in data.items() if k in Session.__dataclass_fields__})
    except (InvalidToken, ValueError, TypeError):
        return None


def read_session(settings: Settings, request: Request) -> Session | None:
    token = request.cookies.get(COOKIE)
    return unseal(settings, token) if token else None


def set_cookie(settings: Settings, request: Request, response: Response, sess: Session) -> None:
    response.set_cookie(
        COOKIE, seal(settings, sess), max_age=settings.session_hours * 3600, httponly=True, samesite="lax",
        secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https", path="/",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")
