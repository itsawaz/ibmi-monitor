import re
from typing import Literal
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_TABLE_RE = re.compile(r"^[A-Za-z0-9_$#@]+([./][A-Za-z0-9_$#@]+)?$")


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

    pgmref_table: str = "IMPACTLIB.PGMREF"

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
        # The table name is interpolated into SQL, so it must be a plain identifier.
        if not _TABLE_RE.match(v):
            raise ValueError("PGMREF_TABLE must look like LIBRARY.TABLE")
        return v.replace("/", ".")


@lru_cache
def get_settings() -> Settings:
    return Settings()
