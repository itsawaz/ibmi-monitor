"""Single-job drill-down: attributes, job log, locks, open files, call stack."""
import re

from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import Db, QueryError, get_db
from .common import first, like, run

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

_JOB_RE = re.compile(r"^\d{6}/[^/]{1,10}/[^/]{1,10}$")
JOBARG = "CAST(? AS VARCHAR(28))"


def job_name(job: str = Query(..., min_length=10, max_length=40, description="number/user/name")) -> str:
    job = job.strip()
    if not _JOB_RE.match(job):
        raise HTTPException(status_code=422, detail="Job must look like 123456/USER/JOBNAME")
    return job


@router.get("/info")
def info(job: str = Depends(job_name), db: Db = Depends(get_db)):
    """All attributes of one job. Active jobs come from ACTIVE_JOB_INFO, others from JOB_INFO."""
    notes: list[str] = []
    row = None
    # Filter with WHERE: JOB_NAME_FILTER raises SQL0802 for qualified names of other users' jobs.
    for detail in ("ALL", "NONE"):  # some jobs reject detailed info, so retry with less
        try:
            row = first(db.query(
                "job_info",
                f"SELECT * FROM TABLE(QSYS2.ACTIVE_JOB_INFO(DETAILED_INFO => '{detail}')) A WHERE A.JOB_NAME = ?",
                [job], limit=1, ttl=5))
            break
        except QueryError as exc:
            notes.append(f"Detailed info '{detail}' failed: {exc}")
    if row:
        return {"source": "active", "job": row, "notes": notes if row.get("sql_statement_text") is None and notes else []}

    user = job.split("/")[1]
    rows = run(db, "job_info_other",
               "SELECT * FROM TABLE(QSYS2.JOB_INFO(JOB_STATUS_FILTER => '*ALL', JOB_USER_FILTER => CAST(? AS VARCHAR(10)))) J "
               "WHERE J.JOB_NAME = ?", [user, job], limit=1, ttl=5)
    return {"source": "job_info" if rows else "none", "job": first(rows), "notes": notes}


@router.get("/log")
def job_log(
    job: str = Depends(job_name),
    min_severity: int = Query(0, ge=0, le=99),
    q: str = Query("", max_length=60),
    newest_first: bool = True,
    limit: int = Query(300, ge=1, le=2000),
    db: Db = Depends(get_db),
):
    where, params = ["SEVERITY >= ?"], [job, min_severity]
    if q:
        where.append("(UPPER(MESSAGE_TEXT) LIKE ? ESCAPE '\\' OR RTRIM(MESSAGE_ID) LIKE ? ESCAPE '\\' OR UPPER(FROM_PROGRAM) LIKE ? ESCAPE '\\')")
        pat = like(q)
        params += [f"%{pat}%", f"{pat}%", f"%{pat}%"]
    order = "DESC" if newest_first else "ASC"
    sql = (
        "SELECT ORDINAL_POSITION, MESSAGE_TIMESTAMP, MESSAGE_ID, MESSAGE_TYPE, SEVERITY, FROM_USER, "
        "FROM_LIBRARY, FROM_PROGRAM, FROM_MODULE, FROM_PROCEDURE, FROM_INSTRUCTION, TO_LIBRARY, TO_PROGRAM, "
        "TO_MODULE, TO_PROCEDURE, TO_INSTRUCTION, MESSAGE_LIBRARY, MESSAGE_FILE, MESSAGE_TEXT, MESSAGE_SECOND_LEVEL_TEXT "
        f"FROM TABLE(QSYS2.JOBLOG_INFO({JOBARG})) L WHERE {' AND '.join(where)} ORDER BY ORDINAL_POSITION {order}"
    )
    return {"rows": run(db, "job_log", sql, params, limit=limit, ttl=5)}


@router.get("/locks")
def locks(job: str = Depends(job_name), db: Db = Depends(get_db)):
    sql = (
        "SELECT LOCK_CATEGORY, OBJECT_LIBRARY, OBJECT_NAME, OBJECT_TYPE, LOCK_STATE, LOCK_STATUS, LOCK_COUNT, "
        "LOCK_SCOPE, MEMBER_NAME, MEMBER_LOCK_TYPE, THREAD_ID "
        f"FROM TABLE(QSYS2.JOB_LOCK_INFO(JOB_NAME => {JOBARG})) L ORDER BY OBJECT_LIBRARY, OBJECT_NAME"
    )
    return {"rows": run(db, "job_locks", sql, [job], limit=500, ttl=5)}


@router.get("/open-files")
def open_files(job: str = Depends(job_name), db: Db = Depends(get_db)):
    sql = (
        "SELECT LIBRARY_NAME, FILE_NAME, FILE_TYPE, MEMBER_NAME, DEVICE_NAME, RECORD_FORMAT, OPEN_OPTION, "
        "SHARED_OPENS, READ_COUNT, WRITE_COUNT, WRITE_READ_COUNT, OTHER_IO_COUNT, RELATIVE_RECORD_NUMBER, THREAD_ID "
        f"FROM TABLE(QSYS2.OPEN_FILES(JOB_NAME => {JOBARG})) F ORDER BY LIBRARY_NAME, FILE_NAME"
    )
    return {"rows": run(db, "job_open_files", sql, [job], limit=500, ttl=5)}


@router.get("/stack")
def stack(job: str = Depends(job_name), db: Db = Depends(get_db)):
    sql = (
        "SELECT THREAD_ID, ORDINAL_POSITION, ENTRY_TYPE, PROGRAM_LIBRARY_NAME, PROGRAM_NAME, MODULE_LIBRARY_NAME, "
        "MODULE_NAME, PROCEDURE_NAME, STATEMENT_IDENTIFIERS, REQUEST_LEVEL, ACTIVATION_GROUP_NAME "
        f"FROM TABLE(QSYS2.STACK_INFO(JOB_NAME => {JOBARG})) S ORDER BY THREAD_ID, ORDINAL_POSITION"
    )
    return {"rows": run(db, "job_stack", sql, [job], limit=500, ttl=5)}
