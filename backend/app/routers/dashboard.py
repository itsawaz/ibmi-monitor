from typing import Callable

from fastapi import APIRouter, Depends

from ..db import Db, QueryError, get_db

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

JOB_FN = "TABLE(QSYS2.ACTIVE_JOB_INFO(DETAILED_INFO => 'NONE')) A"
JOB_COLS = (
    "JOB_NAME, AUTHORIZATION_NAME, SUBSYSTEM, JOB_TYPE, FUNCTION, JOB_STATUS, CPU_TIME, RUN_PRIORITY"
)

SQL_SYSTEM_STATUS = "SELECT * FROM QSYS2.SYSTEM_STATUS_INFO"
SQL_JOB_STATUS = (
    f"SELECT JOB_STATUS, COUNT(*) AS JOB_COUNT FROM {JOB_FN} GROUP BY JOB_STATUS ORDER BY JOB_COUNT DESC"
)
SQL_MSGW = f"SELECT {JOB_COLS} FROM {JOB_FN} WHERE JOB_STATUS = 'MSGW' ORDER BY CPU_TIME DESC"
SQL_TOP_CPU = f"SELECT {JOB_COLS} FROM {JOB_FN} ORDER BY CPU_TIME DESC"
SQL_SUBSYSTEMS = (
    "SELECT SUBSYSTEM_DESCRIPTION, SUBSYSTEM_DESCRIPTION_LIBRARY, STATUS, "
    "CURRENT_ACTIVE_JOBS, MAXIMUM_ACTIVE_JOBS FROM QSYS2.SUBSYSTEM_INFO "
    "ORDER BY CURRENT_ACTIVE_JOBS DESC"
)
SQL_JOB_QUEUES = "SELECT * FROM QSYS2.JOB_QUEUE_INFO ORDER BY NUMBER_OF_JOBS DESC"
SQL_ASP = "SELECT * FROM QSYS2.ASP_INFO"


def _section(db: Db, errors: dict, name: str, fn: Callable[[], list[dict]]):
    """One failing service (e.g. missing on an older OS release) must not blank the page."""
    try:
        return fn()
    except QueryError as exc:
        errors[name] = str(exc)
        return []


@router.get("/summary")
def summary(db: Db = Depends(get_db)):
    errors: dict[str, str] = {}
    system = _section(db, errors, "system", lambda: db.query("system_status", SQL_SYSTEM_STATUS))
    return {
        "system": system[0] if system else None,
        "job_status_counts": _section(db, errors, "job_status_counts",
                                      lambda: db.query("job_status_counts", SQL_JOB_STATUS)),
        "msgw_jobs": _section(db, errors, "msgw_jobs", lambda: db.query("msgw_jobs", SQL_MSGW, limit=50)),
        "top_cpu_jobs": _section(db, errors, "top_cpu_jobs",
                                 lambda: db.query("top_cpu_jobs", SQL_TOP_CPU, limit=10)),
        "asp": _section(db, errors, "asp", lambda: db.query("asp_info", SQL_ASP)),
        "errors": errors,
    }


@router.get("/subsystems")
def subsystems(db: Db = Depends(get_db)):
    return {"rows": _run(db, "subsystems", SQL_SUBSYSTEMS, [], None)}


@router.get("/job-queues")
def job_queues(db: Db = Depends(get_db)):
    return {"rows": _run(db, "job_queues", SQL_JOB_QUEUES, [], None)}


def _run(db: Db, key: str, sql: str, params: list, limit: int | None):
    from fastapi import HTTPException

    try:
        return db.query(key, sql, params, limit=limit)
    except QueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
