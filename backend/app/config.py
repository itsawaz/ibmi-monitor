import re
from typing import Literal
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_TABLE_RE = re.compile(r"^[A-Za-z0-9_$#@]+([./][A-Za-z0-9_$#@]+)?$")


def validate_table(v: str) -> str:
    """The table name is interpolated into SQL, so it must be a plain identifier."""
    if not _TABLE_RE.match(v):
        raise ValueError("The program reference table must look like LIBRARY.TABLE")
    return v.replace("/", ".").upper()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mock_mode: bool = False
    db_backend: Literal["odbc", "mapepire"] = "odbc"
    ibmi_host: str = ""
    ibmi_user: str = ""
    ibmi_password: str = ""
    odbc_driver: str = "IBM i Access ODBC Driver"
    odbc_connection_string: str = ""
    mapepire_port: int = 8076
    mapepire_ignore_unauthorized: bool = False
    mapepire_ca_path: str = ""
    # Several connections, so one slow query (the history log) does not block everything else.
    mapepire_pool_size: int = 4

    pgmref_table: str = ""

    # --- sign-in and sessions
    # Secret that encrypts the session cookie. Set it on any deployment with more than one process (Vercel).
    app_secret: str = ""
    session_hours: int = 12
    # Hosts a user may sign in to. Anything else is refused so the server cannot be pointed at arbitrary machines.
    allowed_hosts: str = "pub400.com"
    allow_demo: bool = True

    # --- Gemini (optional). Free-tier models, tried in order. A user can also paste their own key at sign-in.
    gemini_api_key: str = ""
    gemini_models: str = "gemini-3.1-flash-lite,gemini-3.5-flash-lite,gemini-3.6-flash"
    # Let signed-in (live) sessions without their own key use GEMINI_API_KEY. Turn off on a public deployment.
    gemini_allow_server_key: bool = True
    ai_requests_per_10min: int = 8

    query_timeout_seconds: int = 30
    max_rows: int = 1000
    cache_ttl_seconds: int = 10
    # Expired results younger than this are still served instantly while a fresh copy loads in the background.
    stale_seconds: int = 180
    # Keep the common screens warm while someone is using the app. Set to false to disable.
    warm_enabled: bool = True
    warm_interval_seconds: int = 30
    # The history log (DSPLOG) is slow to scan on busy systems, so the automatic findings only look back this far.
    findings_event_hours: int = 1
    cors_origins: str = "http://localhost:5173"

    @field_validator("pgmref_table")
    @classmethod
    def _valid_table(cls, v: str) -> str:
        return validate_table(v) if v else ""  # empty means "none chosen yet"


@lru_cache
def get_settings() -> Settings:
    return Settings()
