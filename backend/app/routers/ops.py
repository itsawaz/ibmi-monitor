"""Operations views: subsystems, queues, schedule (WRKJOBSCDE), events, system, and automatic findings."""
from fastapi import APIRouter, Depends, Query

from ..config import Settings
from ..db import Db, QueryError, get_db, get_session_settings
from .common import first, like, opt, run

router = APIRouter(prefix="/api", tags=["operations"])

JOB_LIST_COLS = (
    "JOB_NAME, AUTHORIZATION_NAME, SUBSYSTEM, JOB_TYPE, FUNCTION, JOB_STATUS, CPU_TIME, "
    "TEMPORARY_STORAGE, TOTAL_DISK_IO_COUNT, THREAD_COUNT, RUN_PRIORITY, POOL_NAME"
)
JOB_FN = "TABLE(QSYS2.ACTIVE_JOB_INFO(DETAILED_INFO => 'NONE')) A"


# ------------------------------------------------------------------ jobs list (richer than the overview)

@router.get("/dashboard/jobs")
def jobs(
    status: str = Query("", max_length=10),
    subsystem: str = Query("", max_length=10),
    user: str = Query("", max_length=10),
    name: str = Query("", max_length=30),
    job_type: str = Query("", max_length=5),
    sort: str = Query("cpu_time"),
    limit: int = Query(200, ge=1, le=1000),
    db: Db = Depends(get_db),
):
    where, params = [], []
    for col, val in (("JOB_STATUS", status), ("SUBSYSTEM", subsystem), ("AUTHORIZATION_NAME", user), ("JOB_TYPE", job_type)):
        if val:
            where.append(f"{col} = ?")
            params.append(val.upper())
    if name:
        where.append("UPPER(JOB_NAME) LIKE ? ESCAPE '\\'")
        params.append(f"%{like(name)}%")
    order = {
        "cpu_time": "CPU_TIME", "temporary_storage": "TEMPORARY_STORAGE", "disk_io": "TOTAL_DISK_IO_COUNT",
        "threads": "THREAD_COUNT", "name": "JOB_NAME",
    }.get(sort, "CPU_TIME")
    sql = f"SELECT {JOB_LIST_COLS} FROM {JOB_FN}" + (" WHERE " + " AND ".join(where) if where else "")
    sql += f" ORDER BY {order} {'ASC' if order == 'JOB_NAME' else 'DESC'}"
    return {"rows": run(db, "active_jobs", sql, params, limit=limit)}


# ------------------------------------------------------------------ subsystems

@router.get("/dashboard/subsystems/detail")
def subsystem_detail(name: str = Query(..., max_length=10), library: str = Query("QSYS", max_length=10), db: Db = Depends(get_db)):
    w: list[str] = []
    info = first(run(db, "sbs_detail",
                     "SELECT * FROM QSYS2.SUBSYSTEM_INFO WHERE SUBSYSTEM_DESCRIPTION = ? AND SUBSYSTEM_DESCRIPTION_LIBRARY = ?",
                     [name.upper(), library.upper()], limit=1))
    pools = opt(db, "sbs_pools",
                "SELECT POOL_ID, POOL_NAME, MAXIMUM_ACTIVE_JOBS, POOL_SIZE FROM QSYS2.SUBSYSTEM_POOL_INFO "
                "WHERE SUBSYSTEM_DESCRIPTION = ? AND SUBSYSTEM_DESCRIPTION_LIBRARY = ? ORDER BY POOL_ID",
                [name.upper(), library.upper()], w)
    jobs_ = opt(db, "sbs_jobs",
                f"SELECT {JOB_LIST_COLS} FROM TABLE(QSYS2.ACTIVE_JOB_INFO(SUBSYSTEM_LIST_FILTER => CAST(? AS VARCHAR(10)), "
                "DETAILED_INFO => 'NONE')) A ORDER BY CPU_TIME DESC", [name.upper()], w, limit=500)
    return {"info": info, "pools": pools, "jobs": jobs_, "warnings": w}


# ------------------------------------------------------------------ job queues

@router.get("/dashboard/job-queues/detail")
def jobq_detail(name: str = Query(..., max_length=10), library: str = Query(..., max_length=10), db: Db = Depends(get_db)):
    w: list[str] = []
    info = first(run(db, "jq_detail",
                     "SELECT * FROM QSYS2.JOB_QUEUE_INFO WHERE JOB_QUEUE_NAME = ? AND JOB_QUEUE_LIBRARY = ?",
                     [name.upper(), library.upper()], limit=1))
    jobs_ = opt(db, "jq_jobs",
                "SELECT JOB_NAME, JOB_STATUS, JOB_USER, JOB_TYPE, JOB_QUEUE_PRIORITY, JOB_QUEUE_TIME, "
                "JOB_SCHEDULED_TIME, JOB_ENTERED_SYSTEM_TIME, SUBMITTER_JOB_NAME "
                "FROM TABLE(QSYS2.JOB_INFO(JOB_STATUS_FILTER => '*JOBQ', JOB_USER_FILTER => '*ALL')) J "
                "WHERE J.JOB_QUEUE_NAME = ? AND J.JOB_QUEUE_LIBRARY = ? ORDER BY J.JOB_QUEUE_PRIORITY, J.JOB_ENTERED_SYSTEM_TIME",
                [name.upper(), library.upper()], w, limit=500)
    return {"info": info, "jobs": jobs_, "warnings": w}


# ------------------------------------------------------------------ output queues

@router.get("/dashboard/output-queues")
def outq_list(db: Db = Depends(get_db)):
    sql = (
        "SELECT OUTPUT_QUEUE_NAME, OUTPUT_QUEUE_LIBRARY_NAME, NUMBER_OF_FILES, NUMBER_OF_WRITERS, "
        "OUTPUT_QUEUE_STATUS, WRITER_JOB_NAME, WRITER_JOB_STATUS, PRINTER_DEVICE_NAME, TEXT_DESCRIPTION "
        "FROM QSYS2.OUTPUT_QUEUE_INFO ORDER BY NUMBER_OF_FILES DESC"
    )
    return {"rows": run(db, "outq_list", sql, [], limit=500)}


@router.get("/dashboard/output-queues/detail")
def outq_detail(name: str = Query(..., max_length=10), library: str = Query(..., max_length=10), db: Db = Depends(get_db)):
    w: list[str] = []
    info = first(run(db, "outq_detail",
                     "SELECT * FROM QSYS2.OUTPUT_QUEUE_INFO WHERE OUTPUT_QUEUE_NAME = ? AND OUTPUT_QUEUE_LIBRARY_NAME = ?",
                     [name.upper(), library.upper()], limit=1))
    entries = opt(db, "outq_entries",
                  "SELECT * FROM TABLE(QSYS2.OUTPUT_QUEUE_ENTRIES(CAST(? AS VARCHAR(10)), CAST(? AS VARCHAR(10)), 'NO')) E",
                  [library.upper(), name.upper()], w, limit=300)
    return {"info": info, "entries": entries, "warnings": w}


# ------------------------------------------------------------------ WRKJOBSCDE

@router.get("/schedule")
def schedule(db: Db = Depends(get_db)):
    """Job schedule entries (WRKJOBSCDE). Full rows, the UI chooses which columns to show."""
    rows = run(db, "schedule", "SELECT * FROM QSYS2.SCHEDULED_JOB_INFO ORDER BY SCHEDULED_JOB_ENTRY_NUMBER", [], limit=1000)
    return {"rows": rows}


# ------------------------------------------------------------------ events

EVENT_COLS = (
    "ORDINAL_POSITION, MESSAGE_TIMESTAMP, MESSAGE_ID, MESSAGE_TYPE, SEVERITY, FROM_USER, FROM_JOB, "
    "FROM_PROGRAM, MESSAGE_TEXT, MESSAGE_SECOND_LEVEL_TEXT"
)


@router.get("/events")
def events(
    hours: int = Query(1, ge=1, le=72),
    min_severity: int = Query(0, ge=0, le=99),
    message_id: str = Query("", max_length=7),
    q: str = Query("", max_length=60),
    job: str = Query("", max_length=40),
    limit: int = Query(300, ge=1, le=1000),
    db: Db = Depends(get_db),
):
    """System history log (DSPLOG): job starts and ends, abnormal ends, security and system messages."""
    where, params = ["SEVERITY >= ?"], [min_severity]
    if message_id:
        where.append("RTRIM(MESSAGE_ID) LIKE ? ESCAPE '\\'")
        params.append(like(message_id))
    if q:
        where.append("UPPER(MESSAGE_TEXT) LIKE ? ESCAPE '\\'")
        params.append(f"%{like(q)}%")
    if job:
        where.append("UPPER(FROM_JOB) LIKE ? ESCAPE '\\'")
        params.append(f"%{like(job)}%")
    sql = (
        f"SELECT {EVENT_COLS} FROM TABLE(QSYS2.HISTORY_LOG_INFO(START_TIME => CURRENT TIMESTAMP - {int(hours)} HOURS)) H "
        f"WHERE {' AND '.join(where)} ORDER BY MESSAGE_TIMESTAMP DESC"
    )
    return {"rows": run(db, "events", sql, params, limit=limit, ttl=20)}


@router.get("/events/operator")
def operator_messages(queue: str = Query("QSYSOPR", max_length=10), library: str = Query("QSYS", max_length=10),
                      db: Db = Depends(get_db)):
    sql = (
        "SELECT MESSAGE_TIMESTAMP, MESSAGE_ID, MESSAGE_TYPE, SEVERITY, FROM_JOB, FROM_PROGRAM, MESSAGE_TEXT, "
        "MESSAGE_SECOND_LEVEL_TEXT FROM QSYS2.MESSAGE_QUEUE_INFO WHERE MESSAGE_QUEUE_LIBRARY = ? AND MESSAGE_QUEUE_NAME = ? "
        "ORDER BY MESSAGE_TIMESTAMP DESC"
    )
    return {"rows": run(db, "operator_msgs", sql, [library.upper(), queue.upper()], limit=200, ttl=10)}


# ------------------------------------------------------------------ system

@router.get("/system/pools")
def pools(db: Db = Depends(get_db)):
    sql = (
        "SELECT SYSTEM_POOL_ID, POOL_NAME, CURRENT_SIZE, DEFINED_SIZE, RESERVED_SIZE, MAXIMUM_ACTIVE_THREADS, "
        "CURRENT_THREADS, CURRENT_INELIGIBLE_THREADS, SUBSYSTEM_NAME, DESCRIPTION, PAGING_OPTION, "
        "ELAPSED_TOTAL_FAULTS, ELAPSED_DATABASE_FAULTS, ELAPSED_NON_DATABASE_FAULTS, ELAPSED_ACTIVE_TO_WAIT, "
        "ELAPSED_WAIT_TO_INELIGIBLE, ELAPSED_ACTIVE_TO_INELIGIBLE FROM QSYS2.MEMORY_POOL_INFO ORDER BY SYSTEM_POOL_ID"
    )
    return {"rows": run(db, "mem_pools", sql, [], limit=200)}


@router.get("/system/disks")
def disks(db: Db = Depends(get_db)):
    sql = (
        "SELECT ASP_NUMBER, UNIT_NUMBER, DISK_TYPE, DISK_MODEL, RESOURCE_NAME, UNIT_TYPE, "
        "UNIT_STORAGE_CAPACITY, UNIT_SPACE_AVAILABLE, PERCENT_USED, PROTECTION_TYPE, PROTECTION_STATUS, "
        "HARDWARE_STATUS, ELAPSED_PERCENT_BUSY, ELAPSED_IO_REQUESTS, SSD_LIFE_REMAINING "
        "FROM QSYS2.SYSDISKSTAT ORDER BY ASP_NUMBER, UNIT_NUMBER"
    )
    return {"rows": run(db, "disks", sql, [], limit=500)}


@router.get("/system/values")
def system_values(q: str = Query("", max_length=40), category: str = Query("", max_length=40), db: Db = Depends(get_db)):
    where, params = [], []
    if q:
        where.append("(UPPER(SYSTEM_VALUE_NAME) LIKE ? ESCAPE '\\' OR UPPER(TEXT_DESCRIPTION) LIKE ? ESCAPE '\\')")
        pat = f"%{like(q)}%"
        params += [pat, pat]
    if category:
        where.append("UPPER(CATEGORY) = ?")
        params.append(category.upper())
    sql = "SELECT * FROM QSYS2.SYSTEM_VALUE_INFO" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY SYSTEM_VALUE_NAME"
    return {"rows": run(db, "sysvals", sql, params, limit=600, ttl=60)}


# ------------------------------------------------------------------ automatic findings

def _f(level: str, category: str, title: str, detail: str = "", target: dict | None = None) -> dict:
    return {"level": level, "category": category, "title": title, "detail": detail, "target": target}


@router.get("/findings")
def findings(db: Db = Depends(get_db), s: Settings = Depends(get_session_settings)):
    """Things an operator should look at: waiting jobs, held queues, long batch runs, severe messages."""
    out: list[dict] = []
    w: list[str] = []
    A = "TABLE(QSYS2.ACTIVE_JOB_INFO(DETAILED_INFO => 'NONE')) A"

    for r in opt(db, "f_msgw", f"SELECT JOB_NAME, AUTHORIZATION_NAME, SUBSYSTEM, FUNCTION FROM {A} WHERE JOB_STATUS = 'MSGW'", [], w, 50):
        out.append(_f("critical", "Jobs", f"{r['job_name']} is waiting for a message reply",
                      f"Subsystem {r['subsystem']}, user {r['authorization_name']}, function {r.get('function') or '-'}",
                      {"kind": "job", "args": [r["job_name"]]}))
    for r in opt(db, "f_lckw", f"SELECT JOB_NAME, AUTHORIZATION_NAME, SUBSYSTEM, FUNCTION FROM {A} WHERE JOB_STATUS = 'LCKW'", [], w, 50):
        out.append(_f("warning", "Jobs", f"{r['job_name']} is waiting on a lock",
                      f"Subsystem {r['subsystem']}, user {r['authorization_name']}, function {r.get('function') or '-'}",
                      {"kind": "job", "args": [r["job_name"]]}))
    for r in opt(db, "f_longrun",
                 "SELECT JOB_NAME, AUTHORIZATION_NAME, SUBSYSTEM, FUNCTION, JOB_ACTIVE_TIME FROM "
                 "TABLE(QSYS2.ACTIVE_JOB_INFO(DETAILED_INFO => 'ALL')) A WHERE JOB_TYPE = 'BCH' AND JOB_STATUS = 'RUN' "
                 "AND JOB_ACTIVE_TIME < CURRENT TIMESTAMP - 6 HOURS ORDER BY JOB_ACTIVE_TIME", [], w, 20, ttl=60):
        out.append(_f("warning", "Jobs", f"Batch job {r['job_name']} running more than 6 hours",
                      f"Active since {r['job_active_time']}, function {r.get('function') or '-'}",
                      {"kind": "job", "args": [r["job_name"]]}))
    for r in opt(db, "f_temp",
                 f"SELECT JOB_NAME, TEMPORARY_STORAGE FROM {A} WHERE TEMPORARY_STORAGE > 5000 ORDER BY TEMPORARY_STORAGE DESC", [], w, 10):
        out.append(_f("warning", "Storage", f"{r['job_name']} holds {r['temporary_storage']:,} MB of temporary storage", "",
                      {"kind": "job", "args": [r["job_name"]]}))
    for r in opt(db, "f_jobq",
                 "SELECT JOB_QUEUE_NAME, JOB_QUEUE_LIBRARY, NUMBER_OF_JOBS, SUBSYSTEM_NAME FROM QSYS2.JOB_QUEUE_INFO "
                 "WHERE JOB_QUEUE_STATUS = 'HELD' AND NUMBER_OF_JOBS > 0", [], w, 30):
        out.append(_f("warning", "Queues", f"Job queue {r['job_queue_library']}/{r['job_queue_name']} is held with {r['number_of_jobs']} jobs",
                      "", {"kind": "jobq", "args": [r["job_queue_name"], r["job_queue_library"]]}))
    for r in opt(db, "f_sbs",
                 "SELECT SUBSYSTEM_DESCRIPTION, SUBSYSTEM_DESCRIPTION_LIBRARY, STATUS, CURRENT_ACTIVE_JOBS, MAXIMUM_ACTIVE_JOBS "
                 "FROM QSYS2.SUBSYSTEM_INFO WHERE STATUS <> 'ACTIVE' OR (MAXIMUM_ACTIVE_JOBS IS NOT NULL AND CURRENT_ACTIVE_JOBS >= MAXIMUM_ACTIVE_JOBS)",
                 [], w, 30):
        full = r.get("maximum_active_jobs") is not None and r["current_active_jobs"] >= r["maximum_active_jobs"]
        out.append(_f("warning" if full else "info", "Subsystems",
                      f"Subsystem {r['subsystem_description']} is {'at its job limit' if full else r['status']}",
                      f"{r['current_active_jobs']} active of {r.get('maximum_active_jobs') or 'no limit'}",
                      {"kind": "sbs", "args": [r["subsystem_description"], r["subsystem_description_library"]]}))
    for r in opt(db, "f_outq",
                 "SELECT OUTPUT_QUEUE_NAME, OUTPUT_QUEUE_LIBRARY_NAME, NUMBER_OF_FILES, NUMBER_OF_WRITERS FROM QSYS2.OUTPUT_QUEUE_INFO "
                 "WHERE NUMBER_OF_FILES >= 100 AND NUMBER_OF_WRITERS = 0 ORDER BY NUMBER_OF_FILES DESC", [], w, 10):
        out.append(_f("info", "Queues", f"Output queue {r['output_queue_name']} has {r['number_of_files']} files and no writer", "",
                      {"kind": "outq", "args": [r["output_queue_name"], r["output_queue_library_name"]]}))
    for r in opt(db, "f_sched",
                 "SELECT SCHEDULED_JOB_ENTRY_NUMBER, SCHEDULED_JOB_NAME, STATUS FROM QSYS2.SCHEDULED_JOB_INFO WHERE STATUS = 'HELD'", [], w, 30):
        out.append(_f("info", "Schedule", f"Schedule entry {r['scheduled_job_name']} is held", "",
                      {"kind": "sched", "args": [str(r["scheduled_job_entry_number"])]}))
    for r in opt(db, "f_events",
                 "SELECT MESSAGE_ID, COUNT(*) AS OCCURRENCES, MAX(MESSAGE_TIMESTAMP) AS LAST_SEEN, MAX(SEVERITY) AS SEVERITY, "
                 f"MIN(MESSAGE_TEXT) AS SAMPLE_TEXT FROM TABLE(QSYS2.HISTORY_LOG_INFO(START_TIME => CURRENT TIMESTAMP - {int(s.findings_event_hours)} HOURS)) H "
                 "WHERE SEVERITY >= 40 GROUP BY MESSAGE_ID ORDER BY OCCURRENCES DESC", [], w, 15, ttl=120):
        mid = r.get("message_id") or ""
        out.append(_f("critical" if r["severity"] >= 60 else "warning", "Events",
                      f"{mid or '(no message id)'} x{r['occurrences']} in the last {s.findings_event_hours}h (severity {r['severity']})",
                      str(r.get("sample_text") or ""), {"kind": "events", "args": [mid]}))
    for r in opt(db, "f_asp", "SELECT SYSTEM_ASP_USED FROM QSYS2.SYSTEM_STATUS_INFO", [], w, 1):
        used = float(r["system_asp_used"] or 0)
        if used >= 80:
            out.append(_f("critical" if used >= 90 else "warning", "Storage", f"System ASP is {used:.1f}% used", "",
                          {"kind": "system", "args": []}))

    order = {"critical": 0, "warning": 1, "info": 2}
    out.sort(key=lambda f: order[f["level"]])
    counts = {k: sum(1 for f in out if f["level"] == k) for k in order}
    return {"findings": out, "counts": counts, "warnings": w}
