"""Deep analysis: workload, storage, database, security, network, reliability and messages.

Every module returns the same shape so the screens and the AI report can treat them alike:

    {"module", "title", "kpis": [{label, value, unit, level}], "checks": [{status, title, detail, recommendation}],
     "tables": [{key, title, hint, rows, link?}], "warnings": [...]}

`status` is ok | warn | fail | info. Each query runs on its own pooled connection in parallel, and one that fails
(for example for lack of authority) becomes a warning instead of failing the module.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import Db, QueryError, get_db
from .common import like

router = APIRouter(prefix="/api/analysis", tags=["analysis"])

A_NONE = "TABLE(QSYS2.ACTIVE_JOB_INFO(DETAILED_INFO => 'NONE')) A"
A_ALL = "TABLE(QSYS2.ACTIVE_JOB_INFO(DETAILED_INFO => 'ALL')) A"
JOB_COLS = "JOB_NAME, AUTHORIZATION_NAME, SUBSYSTEM, JOB_TYPE, FUNCTION, JOB_STATUS, CPU_TIME, TEMPORARY_STORAGE, TOTAL_DISK_IO_COUNT, THREAD_COUNT"


# ------------------------------------------------------------------ helpers

class Module:
    def __init__(self, module: str, title: str):
        self.d: dict[str, Any] = {"module": module, "title": title, "kpis": [], "checks": [], "tables": [], "warnings": []}

    def kpi(self, label: str, value: Any, unit: str = "", level: str | None = None):
        self.d["kpis"].append({"label": label, "value": value, "unit": unit, "level": level})

    def check(self, status: str, title: str, detail: str = "", recommendation: str = ""):
        self.d["checks"].append({"status": status, "title": title, "detail": detail, "recommendation": recommendation})

    def table(self, key: str, title: str, rows: list[dict], hint: str = "", link: dict | None = None, columns: list[str] | None = None):
        self.d["tables"].append({"key": key, "title": title, "hint": hint, "rows": rows, "link": link, "columns": columns})

    def warn(self, text: str):
        self.d["warnings"].append(text)


def par(tasks: dict[str, Callable[[], Any]]) -> dict[str, Any]:
    """Run queries side by side. A failure is returned as the exception, never raised."""
    out: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {k: ex.submit(fn) for k, fn in tasks.items()}
        for k, f in futs.items():
            try:
                out[k] = f.result()
            except Exception as exc:  # QueryError and anything unexpected
                out[k] = exc
    return out


def rows_of(m: Module, res: Any, what: str) -> list[dict]:
    """Rows from a parallel result, or [] with a plain warning when the query failed."""
    if isinstance(res, Exception):
        text = str(res)
        if "SQL0443" in text or "SQL0551" in text or "SQL0204" in text:
            m.warn(f"{what}: not available to this profile ({'no authority' if 'SQL0204' not in text else 'not on this system release'}).")
        else:
            m.warn(f"{what}: {text[:140]}")
        return []
    return res


def Q(db: Db, key: str, sql: str, params: list | None = None, limit: int = 500, ttl: int = 60) -> Callable[[], list[dict]]:
    return lambda: db.query(key, sql, params or [], limit=limit, ttl=ttl)


def num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def fmt_gb(mb: float) -> str:
    return f"{mb / 1024:,.1f} GB" if mb >= 1024 else f"{mb:,.0f} MB"


def level(value: float, warn: float, bad: float) -> str:
    return "bad" if value >= bad else "warn" if value >= warn else "ok"


def pattern(db: Db, library: str) -> str:
    """LIKE pattern for the library box. Empty means the signed-in user's libraries."""
    base = library.strip() or f"{(db.s.ibmi_user or '').upper()}*"
    return like(base) if base else "%"


def ibmi_now(db: Db) -> Callable[[], datetime]:
    """The IBM i's own clock. Its time zone can differ from the server running this app."""
    def get() -> datetime:
        rows = db.query("an_now", "SELECT CURRENT TIMESTAMP AS NOW FROM SYSIBM.SYSDUMMY1", [], limit=1, ttl=0)
        return parse_ts(rows[0]["now"]) or datetime.now()
    return get


def parse_ts(v: Any) -> datetime | None:
    if not v:
        return None
    s = str(v).replace("T", " ")[:19]
    for f in ("%Y-%m-%d %H:%M:%S", "%y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------ workload

@router.get("/workload")
def workload(db: Db = Depends(get_db)):
    m = Module("workload", "Workload and jobs")
    r = par({
        "sub": Q(db, "an_sub", f"SELECT SUBSYSTEM, JOB_TYPE, COUNT(*) AS JOBS, SUM(TEMPORARY_STORAGE) AS TEMP_MB, SUM(CPU_TIME) AS CPU_MS, SUM(THREAD_COUNT) AS THREADS FROM {A_NONE} GROUP BY SUBSYSTEM, JOB_TYPE ORDER BY JOBS DESC", limit=60),
        "user": Q(db, "an_user", f"SELECT AUTHORIZATION_NAME, COUNT(*) AS JOBS, SUM(CPU_TIME) AS CPU_MS, SUM(TEMPORARY_STORAGE) AS TEMP_MB, SUM(TOTAL_DISK_IO_COUNT) AS DISK_IO FROM {A_NONE} GROUP BY AUTHORIZATION_NAME ORDER BY CPU_MS DESC", limit=40),
        "ip": Q(db, "an_ip", f"SELECT CLIENT_IP_ADDRESS, COUNT(*) AS JOBS, COUNT(DISTINCT AUTHORIZATION_NAME) AS USERS, SUM(CPU_TIME) AS CPU_MS FROM {A_ALL} WHERE CLIENT_IP_ADDRESS IS NOT NULL GROUP BY CLIENT_IP_ADDRESS ORDER BY JOBS DESC", limit=20),
        "long": Q(db, "an_long", f"SELECT {JOB_COLS}, JOB_ACTIVE_TIME, TIMESTAMPDIFF(4, CHAR(CURRENT TIMESTAMP - JOB_ACTIVE_TIME)) AS ACTIVE_MINUTES FROM {A_ALL} WHERE JOB_TYPE = 'BCH' AND JOB_STATUS IN ('RUN','LCKW','MSGW') AND JOB_ACTIVE_TIME < CURRENT TIMESTAMP - 2 HOURS ORDER BY JOB_ACTIVE_TIME", limit=25),
        "lockwait": Q(db, "an_lockwait", f"SELECT {JOB_COLS}, DATABASE_LOCK_WAITS, DATABASE_LOCK_WAIT_TIME FROM {A_ALL} WHERE DATABASE_LOCK_WAITS > 0 ORDER BY DATABASE_LOCK_WAIT_TIME DESC", limit=12),
        "io": Q(db, "an_io", f"SELECT {JOB_COLS} FROM {A_NONE} ORDER BY TOTAL_DISK_IO_COUNT DESC", limit=10),
        "temp": Q(db, "an_temp", f"SELECT {JOB_COLS} FROM {A_NONE} ORDER BY TEMPORARY_STORAGE DESC", limit=10),
        "waiting": Q(db, "an_waiting", f"SELECT {JOB_COLS} FROM {A_NONE} WHERE JOB_STATUS IN ('MSGW','LCKW') ORDER BY JOB_STATUS, CPU_TIME DESC", limit=40),
    })
    sub, usr, ip = rows_of(m, r["sub"], "Jobs by subsystem"), rows_of(m, r["user"], "Jobs by user"), rows_of(m, r["ip"], "Jobs by client address")
    long_, lockw = rows_of(m, r["long"], "Long-running batch"), rows_of(m, r["lockwait"], "Lock waits")
    io, temp, waiting = rows_of(m, r["io"], "Disk I/O"), rows_of(m, r["temp"], "Temporary storage"), rows_of(m, r["waiting"], "Waiting jobs")

    total = int(sum(num(x["jobs"]) for x in sub))
    temp_total = sum(num(x["temp_mb"]) for x in sub)
    m.kpi("Active jobs", total)
    m.kpi("Subsystems with jobs", len({x["subsystem"] for x in sub}))
    m.kpi("Distinct users", len(usr))
    m.kpi("Temp storage in jobs", fmt_gb(temp_total), level=level(temp_total / 1024, 50, 200))
    m.kpi("Client addresses", len(ip))

    msgw = [w for w in waiting if w["job_status"] == "MSGW"]
    lckw = [w for w in waiting if w["job_status"] == "LCKW"]
    m.check("fail" if msgw else "ok", f"{len(msgw)} job(s) waiting for a message reply" if msgw else "No jobs are waiting for a message reply",
            ", ".join(w["job_name"] for w in msgw[:5]),
            "Open each job, read the last job log messages and reply or fix the cause. A MSGW job does no work until answered." if msgw else "")
    m.check("warn" if lckw else "ok", f"{len(lckw)} job(s) waiting on a lock" if lckw else "No jobs are waiting on a lock",
            ", ".join(w["job_name"] for w in lckw[:5]),
            "Find the lock holder (Locks tab of the job, or WRKOBJLCK) before ending anything." if lckw else "")
    old = [j for j in long_ if num(j.get("active_minutes")) > 360]
    m.check("warn" if old else "ok", f"{len(old)} batch job(s) active for more than 6 hours" if old else "No batch job has run for more than 6 hours",
            "; ".join(f"{j['job_name']} since {str(j['job_active_time'])[:16]}" for j in old[:4]),
            "Confirm each is expected (month end, backups). Compare with the usual run time before intervening." if old else "")
    hog = [j for j in temp if num(j["temporary_storage"]) > 5000]
    m.check("warn" if hog else "ok", f"{len(hog)} job(s) hold over 5 GB of temporary storage" if hog else "No job holds a large amount of temporary storage",
            ", ".join(f"{j['job_name']} {fmt_gb(num(j['temporary_storage']))}" for j in hog[:4]),
            "Large temporary storage usually means a runaway query or a loop. Check the job's SQL and call stack." if hog else "")
    pj = [u for u in usr if u["authorization_name"] not in ("QSYS", "QUSER")]
    if sub:
        cpu_all = sum(num(x["cpu_ms"]) for x in usr) or 1
        top = max(usr, key=lambda x: num(x["cpu_ms"])) if usr else None
        if top and num(top["cpu_ms"]) / cpu_all > 0.4:
            m.check("info", f"{top['authorization_name']} accounts for {num(top['cpu_ms']) / cpu_all:.0%} of CPU used by current jobs",
                    f"{num(top['cpu_ms']) / 1000:,.0f} CPU seconds across {int(num(top['jobs']))} job{'' if num(top['jobs']) == 1 else 's'}", "Check whether that workload is expected and whether it can be scheduled off peak.")
    srv = [x for x in sub if x["job_type"] == "PJ"]
    if srv and sum(num(x["jobs"]) for x in srv) > 300:
        m.check("info", f"{int(sum(num(x['jobs']) for x in srv))} prestart/server jobs are active",
                "Database and file server connections each hold a prestart job.", "A count that keeps growing can mean client applications are not closing connections.")
    if ip:
        busiest = ip[0]
        m.check("info", f"Busiest client address {busiest['client_ip_address']} has {busiest['jobs']} jobs", f"{busiest['users']} distinct user(s)",
                "Many jobs from one address with one user suggests a connection pool or a runaway client." if num(busiest["users"]) <= 1 and num(busiest["jobs"]) > 50 else "")

    link = {"kind": "job", "field": "job_name"}
    m.table("waiting", "Jobs waiting on a message or a lock", waiting, "Click a job for its log, locks and call stack.", link)
    m.table("long", "Batch jobs active for more than 2 hours", long_, "", link)
    m.table("lockwait", "Jobs with the most database lock wait time", lockw, "Lock wait time is in milliseconds.", link)
    m.table("temp", "Top temporary storage (MB)", temp, "", link)
    m.table("io", "Top disk I/O", io, "", link)
    m.table("sub", "Jobs by subsystem and type", sub, "cpu_ms is CPU used so far by the jobs now active.")
    m.table("user", "Jobs by user", usr)
    m.table("ip", "Jobs by client address", ip, "Where server jobs are connected from.")
    return m.d


# ------------------------------------------------------------------ storage

@router.get("/storage")
def storage(library: str = Query("", max_length=40), db: Db = Depends(get_db)):
    m = Module("storage", "Storage and memory")
    pat = pattern(db, library)
    r = par({
        "status": Q(db, "an_status", "SELECT SYSTEM_ASP_USED, CURRENT_TEMPORARY_STORAGE, MAXIMUM_TEMPORARY_STORAGE_USED, MAIN_STORAGE_SIZE FROM QSYS2.SYSTEM_STATUS_INFO", limit=1),
        "asp": Q(db, "an_asp", "SELECT ASP_NUMBER, TOTAL_CAPACITY, TOTAL_CAPACITY_AVAILABLE, STORAGE_THRESHOLD_PERCENTAGE FROM QSYS2.ASP_INFO", limit=20),
        "disks": Q(db, "an_disks", "SELECT ASP_NUMBER, UNIT_NUMBER, DISK_TYPE, UNIT_STORAGE_CAPACITY, UNIT_SPACE_AVAILABLE, PERCENT_USED, ELAPSED_PERCENT_BUSY, HARDWARE_STATUS, PROTECTION_STATUS, SSD_LIFE_REMAINING FROM QSYS2.SYSDISKSTAT ORDER BY PERCENT_USED DESC", limit=300),
        "pools": Q(db, "an_pools", "SELECT SYSTEM_POOL_ID, POOL_NAME, CURRENT_SIZE, DEFINED_SIZE, CURRENT_THREADS, CURRENT_INELIGIBLE_THREADS, MAXIMUM_ACTIVE_THREADS, ELAPSED_TOTAL_FAULTS, ELAPSED_DATABASE_FAULTS, ELAPSED_NON_DATABASE_FAULTS, ELAPSED_TIME, SUBSYSTEM_NAME FROM QSYS2.MEMORY_POOL_INFO ORDER BY SYSTEM_POOL_ID", limit=60),
        "tables": Q(db, "an_tables", "SELECT TABLE_SCHEMA, TABLE_NAME, NUMBER_ROWS, NUMBER_DELETED_ROWS, DATA_SIZE, LAST_USED_TIMESTAMP, LAST_CHANGE_TIMESTAMP FROM QSYS2.SYSPARTITIONSTAT WHERE UPPER(RTRIM(TABLE_SCHEMA)) LIKE ? ESCAPE '\\' ORDER BY DATA_SIZE DESC", [pat], limit=25, ttl=120),
    })
    st = (rows_of(m, r["status"], "System status") or [{}])[0]
    asp, disks = rows_of(m, r["asp"], "ASP"), rows_of(m, r["disks"], "Disk units")
    pools, tables = rows_of(m, r["pools"], "Memory pools"), rows_of(m, r["tables"], "Largest tables")

    used = num(st.get("system_asp_used"))
    m.kpi("System ASP used", f"{used:.1f}", "%", level(used, 75, 90))
    cap = sum(num(a["total_capacity"]) for a in asp)
    free = sum(num(a["total_capacity_available"]) for a in asp)
    if cap:
        m.kpi("Disk capacity", fmt_gb(cap), "", None)
        m.kpi("Free", fmt_gb(free), "", level(100 - free / cap * 100, 75, 90))
    cur_t, max_t = num(st.get("current_temporary_storage")), num(st.get("maximum_temporary_storage_used"))
    m.kpi("Temporary storage now", fmt_gb(cur_t))
    m.kpi("Disk units", len(disks))
    m.kpi("Main memory", f"{num(st.get('main_storage_size')) / 1048576:,.0f}", "GB")

    thr = num(asp[0]["storage_threshold_percentage"]) if asp and asp[0].get("storage_threshold_percentage") else 90
    m.check("fail" if used >= thr else "warn" if used >= thr - 10 else "ok", f"System ASP is {used:.1f}% used (threshold {thr:.0f}%)",
            f"{fmt_gb(free)} free of {fmt_gb(cap)}" if cap else "",
            "Plan capacity now. Find large or unused objects, clear old journal receivers and spooled files." if used >= thr - 10 else "")
    if disks:
        pcts = [num(d["percent_used"]) for d in disks]
        spread = max(pcts) - min(pcts)
        m.check("warn" if spread > 25 else "ok", f"Disk usage varies {spread:.0f} points between units (min {min(pcts):.0f}%, max {max(pcts):.0f}%)",
                "", "Large imbalance after adding disks can be fixed with a disk balance (STRASPBAL) during a quiet period." if spread > 25 else "")
        busy = [d for d in disks if num(d["elapsed_percent_busy"]) > 40]
        m.check("warn" if busy else "ok", f"{len(busy)} disk unit(s) more than 40% busy" if busy else "No disk unit is heavily busy",
                ", ".join(f"unit {d['unit_number']} {num(d['elapsed_percent_busy']):.0f}%" for d in busy[:5]), "Look for the jobs with the most disk I/O (Workload tab)." if busy else "")
        worn = [d for d in disks if d.get("ssd_life_remaining") is not None and 0 <= num(d["ssd_life_remaining"]) < 20]
        if worn:
            m.check("warn", f"{len(worn)} SSD unit(s) have less than 20% life left", ", ".join(f"unit {d['unit_number']} {d['ssd_life_remaining']}%" for d in worn[:5]), "Plan replacement before the wear limit.")
        bad = [d for d in disks if str(d.get("hardware_status") or "").upper() not in ("", "OPERATIONAL", "ACTIVE", "*OPERATIONAL", "NONE")]
        if bad:
            m.check("fail", f"{len(bad)} disk unit(s) report a hardware status other than operational", ", ".join(f"unit {d['unit_number']}: {d['hardware_status']}" for d in bad[:5]), "Check the service action log and hardware.")
    if max_t and cur_t / max_t > 0.8:
        m.check("warn", f"Temporary storage is at {cur_t / max_t:.0%} of its peak ({fmt_gb(cur_t)})", "", "Look for jobs holding temporary storage (Workload tab).")
    inel = [p for p in pools if num(p["current_ineligible_threads"]) > 0]
    m.check("warn" if inel else "ok", f"{len(inel)} memory pool(s) have ineligible threads" if inel else "No memory pool has ineligible threads",
            ", ".join(f"{p['pool_name']} ({p['current_ineligible_threads']})" for p in inel[:4]),
            "Ineligible threads wait for memory. Increase the pool size or the activity level." if inel else "")
    faulty = [p for p in pools if num(p["elapsed_time"]) > 0 and num(p["elapsed_total_faults"]) / max(num(p["elapsed_time"]), 1) > 100]
    if faulty:
        m.check("info", f"{len(faulty)} pool(s) show a high page fault rate", ", ".join(p["pool_name"] for p in faulty[:4]), "Compare with the pool size and the number of active threads.")
    big = [t for t in tables if num(t["number_deleted_rows"]) > 0.2 * (num(t["number_rows"]) + num(t["number_deleted_rows"])) and num(t["number_deleted_rows"]) > 10000]
    if big:
        m.check("info", f"{len(big)} large table(s) hold over 20% deleted rows", ", ".join(f"{t['table_schema']}/{t['table_name']}" for t in big[:4]), "Reorganize them (RGZPFM) to recover space and speed up scans.")

    m.table("disks", "Disk units", disks, "Sorted by percent used. Click a row for every column.")
    m.table("pools", "Memory pools", pools)
    m.table("tables", f"Largest tables in libraries like {library or (db.s.ibmi_user or '').upper() + '*'}", tables, "Change the library box to look at another library (use * as a wildcard).")
    return m.d


# ------------------------------------------------------------------ database

@router.get("/database")
def database(library: str = Query("", max_length=40), db: Db = Depends(get_db)):
    m = Module("database", "Database health")
    pat = pattern(db, library)
    r = par({
        "advice": Q(db, "an_ixadv", "SELECT TABLE_SCHEMA, TABLE_NAME, KEY_COLUMNS_ADVISED, INDEX_TYPE, TIMES_ADVISED, LAST_ADVISED, ESTIMATED_CREATION_TIME, MOST_EXPENSIVE_QUERY, AVERAGE_QUERY_ESTIMATE, TABLE_SIZE FROM QSYS2.SYSIXADV WHERE UPPER(RTRIM(TABLE_SCHEMA)) LIKE ? ESCAPE '\\' ORDER BY TIMES_ADVISED DESC", [pat], limit=30, ttl=120),
        "unused": Q(db, "an_unused_ix", "SELECT INDEX_SCHEMA, INDEX_NAME, TABLE_SCHEMA, TABLE_NAME, LAST_QUERY_USE, QUERY_USE_COUNT, INDEX_SIZE FROM QSYS2.SYSINDEXSTAT WHERE UPPER(RTRIM(TABLE_SCHEMA)) LIKE ? ESCAPE '\\' AND (QUERY_USE_COUNT IS NULL OR QUERY_USE_COUNT = 0) ORDER BY INDEX_SIZE DESC", [pat], limit=30, ttl=120),
        "reorg": Q(db, "an_reorg", "SELECT TABLE_SCHEMA, TABLE_NAME, NUMBER_ROWS, NUMBER_DELETED_ROWS, DATA_SIZE, LAST_CHANGE_TIMESTAMP FROM QSYS2.SYSPARTITIONSTAT WHERE UPPER(RTRIM(TABLE_SCHEMA)) LIKE ? ESCAPE '\\' AND NUMBER_DELETED_ROWS > 0 ORDER BY NUMBER_DELETED_ROWS DESC", [pat], limit=25, ttl=120),
        "journals": Q(db, "an_journals", "SELECT JOURNAL_NAME, JOURNAL_LIBRARY, JOURNAL_TYPE, JOURNAL_STATE, ATTACHED_JOURNAL_RECEIVER_NAME, NUMBER_JOURNAL_RECEIVERS, TOTAL_SIZE_JOURNAL_RECEIVERS, DELETE_RECEIVER_OPTION FROM QSYS2.JOURNAL_INFO ORDER BY TOTAL_SIZE_JOURNAL_RECEIVERS DESC", limit=40, ttl=120),
    })
    advice, unused = rows_of(m, r["advice"], "Index advice"), rows_of(m, r["unused"], "Index usage")
    reorg, journals = rows_of(m, r["reorg"], "Deleted rows"), rows_of(m, r["journals"], "Journals")

    m.kpi("Advised indexes", len(advice))
    m.kpi("Unused indexes", len(unused))
    m.kpi("Tables with deleted rows", len(reorg))
    m.kpi("Journals seen", len(journals))

    hot = [a for a in advice if num(a["times_advised"]) >= 100]
    m.check("warn" if hot else "ok" if advice else "info", f"{len(hot)} index(es) advised 100 times or more" if hot else ("Index advice exists but none is heavily repeated" if advice else "No index advice for this library"),
            "; ".join(f"{a['table_schema']}/{a['table_name']} ({a['key_columns_advised']}) x{a['times_advised']}" for a in hot[:3]),
            "Create the advised indexes that queries ask for most often. Test the plan first (Visual Explain)." if hot else "")
    wasteful = [u for u in unused if num(u["index_size"]) > 10_000_000]
    m.check("info" if unused else "ok", f"{len(unused)} index(es) never used by a query" if unused else "Every index in scope has been used by a query",
            f"{len(wasteful)} of them are over 10 MB" if wasteful else "",
            "Indexes also maintain themselves on every write. Drop ones that stay unused over a full business cycle." if unused else "")
    frag = [t for t in reorg if num(t["number_deleted_rows"]) > 0.2 * (num(t["number_rows"]) + num(t["number_deleted_rows"])) and num(t["number_deleted_rows"]) > 10000]
    m.check("warn" if frag else "ok", f"{len(frag)} table(s) have over 20% deleted rows" if frag else "No table carries a large share of deleted rows",
            ", ".join(f"{t['table_schema']}/{t['table_name']} ({num(t['number_deleted_rows']):,.0f})" for t in frag[:4]),
            "Reorganize (RGZPFM) in a maintenance window, or change the file to reuse deleted records." if frag else "")
    inactive = [j for j in journals if str(j.get("journal_state") or "").upper() not in ("*ACTIVE", "ACTIVE", "")]
    m.check("fail" if inactive else "ok", f"{len(inactive)} journal(s) are not active" if inactive else "All journals seen are active",
            ", ".join(f"{j['journal_library']}/{j['journal_name']} {j['journal_state']}" for j in inactive[:4]),
            "An inactive journal means changes are not being recorded. Find out why before the next backup." if inactive else "")
    piled = [j for j in journals if num(j["number_journal_receivers"]) > 50 or (num(j["total_size_journal_receivers"]) > 50_000_000_000)]
    manual = [j for j in piled if str(j.get("delete_receiver_option") or "").upper() in ("NO", "*NO")]
    m.check("warn" if manual else "ok", f"{len(manual)} journal(s) keep many receivers and do not delete old ones" if manual else "No journal is piling up receivers",
            ", ".join(f"{j['journal_library']}/{j['journal_name']} ({j['number_journal_receivers']} receivers)" for j in manual[:4]),
            "Old receivers use disk. Save them, then delete, or let the system manage them (MNGRCV(*SYSTEM) with DLTRCV(*YES))." if manual else "")

    m.table("advice", "Index advice, most requested first", advice, "From the system's own index advisor (QSYS2.SYSIXADV).")
    m.table("unused", "Indexes no query has used", unused, "From QSYS2.SYSINDEXSTAT. Statistics start when the system is restarted or reset.")
    m.table("reorg", "Tables with deleted rows", reorg)
    m.table("journals", "Journals, largest receivers first", journals, "Seen by your profile, on the whole system.")
    return m.d


# ------------------------------------------------------------------ security

SYSVAL_NAMES = ["QSECURITY", "QPWDLVL", "QMAXSIGN", "QMAXSGNACN", "QAUDCTL", "QAUDLVL", "QINACTITV", "QALWOBJRST", "QPWDMINLEN",
                "QPWDEXPITV", "QLMTSECOFR", "QRMTSIGN", "QPWDRQDDIF", "QDSPSGNINF", "QCRTAUT"]


def _val(rows: list[dict], name: str) -> str | None:
    """A system value as text. Padded numbers lose their zeros. None when missing or hidden from this profile."""
    for r in rows:
        if r["system_value_name"] == name:
            v = str(r.get("current_character_value") if r.get("current_character_value") not in (None, "") else r.get("current_numeric_value") or "").strip()
            if v == "*NOTAVL":
                return None
            return str(int(v)) if re.fullmatch(r"0+\d*|\d+", v) and v else v
    return None


@router.get("/security")
def security(db: Db = Depends(get_db)):
    m = Module("security", "Security review")
    names = ",".join(f"'{n}'" for n in SYSVAL_NAMES)  # fixed list, not user input
    r = par({
        "vals": Q(db, "an_sysvals", f"SELECT SYSTEM_VALUE_NAME, CURRENT_NUMERIC_VALUE, CURRENT_CHARACTER_VALUE, TEXT_DESCRIPTION, SHIPPED_DEFAULT_VALUE FROM QSYS2.SYSTEM_VALUE_INFO WHERE SYSTEM_VALUE_NAME IN ({names}) ORDER BY SYSTEM_VALUE_NAME", limit=40, ttl=300),
        "now": ibmi_now(db),
        "users": Q(db, "an_users", "SELECT AUTHORIZATION_NAME, STATUS, USER_CLASS_NAME, SPECIAL_AUTHORITIES, GROUP_PROFILE_NAME, PREVIOUS_SIGNON, SIGN_ON_ATTEMPTS_NOT_VALID, PASSWORD_CHANGE_DATE, DAYS_UNTIL_PASSWORD_EXPIRES, NO_PASSWORD_INDICATOR, SET_PASSWORD_TO_EXPIRE FROM QSYS2.USER_INFO", limit=1000, ttl=120),
    })
    vals, users = rows_of(m, r["vals"], "System values"), rows_of(m, r["users"], "User profiles")
    now = r["now"] if isinstance(r["now"], datetime) else datetime.now()

    def num_of(name):
        v = _val(vals, name)
        try:
            return float(v) if v not in (None, "") else None
        except ValueError:
            return None

    hidden = [r["system_value_name"] for r in vals if str(r.get("current_character_value") or "").strip() == "*NOTAVL"]
    if hidden:
        m.check("info", f"{len(hidden)} security value(s) cannot be read by this profile", ", ".join(hidden),
                "These need *AUDIT or *ALLOBJ authority. Sign in with a profile that has it for a complete review.")
    sec = num_of("QSECURITY")
    if sec is not None:
        m.check("ok" if sec >= 50 else "warn" if sec >= 40 else "fail", f"Security level is {sec:.0f}",
                "50 enforces object integrity protection. 40 is the minimum recommended. Below 40 programs can bypass authority.",
                "" if sec >= 50 else "Raise QSECURITY to 50 after testing applications, since it takes effect at the next IPL.")
    pw = num_of("QPWDLVL")
    if pw is not None:
        m.check("ok" if pw >= 2 else "warn", f"Password level is {pw:.0f}", "Levels 2 and 3 allow passwords up to 128 characters and are stored with stronger hashing.", "" if pw >= 2 else "Plan a move to password level 2 or 3.")
    mx = _val(vals, "QMAXSIGN")
    if mx is not None:
        try:
            ok = 0 < int(mx) <= 5
        except ValueError:
            ok = False
        m.check("ok" if ok else "warn", f"Maximum failed sign-on attempts is {mx}", "Limits password guessing.", "" if ok else "Set QMAXSIGN to 3 to 5 (not *NOMAX).")
    act = _val(vals, "QMAXSGNACN")
    if act is not None:
        m.check("ok" if act in ("2", "3") else "warn", f"Action after too many failed sign-ons is {act}", "1 disables the device, 2 the profile, 3 both.", "" if act in ("2", "3") else "Use 2 or 3 so guessed profiles are disabled.")
    aud = _val(vals, "QAUDCTL")
    if aud is not None:
        m.check("ok" if "*AUDLVL" in aud or "*OBJAUD" in aud else "warn", f"Security auditing control is '{aud or 'none'}'", "Auditing records security events for review.",
                "" if "*AUDLVL" in aud else "Turn on auditing (QAUDCTL *AUDLVL) and choose QAUDLVL values such as *AUTFAIL *CREATE *DELETE *SECURITY *SAVRST.")
    inact = _val(vals, "QINACTITV")
    if inact is not None:
        m.check("ok" if inact not in ("*NONE", "") else "warn", f"Inactive job time-out is {inact or '*NONE'}", "", "" if inact not in ("*NONE", "") else "Set a time-out (for example 60 minutes) so abandoned sessions end.")
    alw = _val(vals, "QALWOBJRST")
    if alw is not None:
        m.check("ok" if "*ALL" not in alw else "warn", f"Restore of security-sensitive objects is '{alw}'", "*ALL lets objects that could bypass security be restored.", "" if "*ALL" not in alw else "Use *NONE in normal operation. Change it only while restoring.")
    minlen = num_of("QPWDMINLEN")
    if minlen is not None:
        m.check("ok" if minlen >= 8 else "warn", f"Minimum password length is {minlen:.0f}", "", "" if minlen >= 8 else "Require at least 8 characters.")
    exp = _val(vals, "QPWDEXPITV")
    if exp is not None:
        m.check("ok" if exp not in ("*NOMAX", "0") else "info", f"Password expiry interval is {exp} days", "", "Consider a finite interval, following your policy." if exp in ("*NOMAX", "0") else "")
    lim = _val(vals, "QLMTSECOFR")
    if lim is not None:
        m.check("ok" if lim == "1" else "warn", f"Limit security officer sign-on is {lim}", "1 stops QSECOFR and *ALLOBJ profiles signing on at any device.", "" if lim == "1" else "Set QLMTSECOFR to 1.")

    n = len(users)
    m.kpi("Profiles visible to you", n)
    if users:
        spec = lambda u: str(u.get("special_authorities") or "")
        allobj = [u for u in users if "*ALLOBJ" in spec(u)]
        secadm = [u for u in users if "*SECADM" in spec(u)]
        disabled = [u for u in users if str(u.get("status") or "") == "*DISABLED"]
        expired = [u for u in users if u.get("days_until_password_expires") not in (None, "") and num(u["days_until_password_expires"]) < 0]
        failed = [u for u in users if num(u.get("sign_on_attempts_not_valid")) > 0]
        nopw = [u for u in users if str(u.get("no_password_indicator") or "").upper() == "YES"]
        m.kpi("With *ALLOBJ", len(allobj), level="warn" if len(allobj) > 5 else None)
        m.kpi("Disabled", len(disabled))
        m.check("warn" if len(allobj) > 5 else "info", f"{len(allobj)} visible profile(s) hold *ALLOBJ", ", ".join(u["authorization_name"] for u in allobj[:8]),
                "Keep *ALLOBJ to a handful of named administrators. Review each one regularly." if len(allobj) > 5 else "")
        if secadm:
            m.check("info", f"{len(secadm)} visible profile(s) hold *SECADM", ", ".join(u["authorization_name"] for u in secadm[:8]), "")
        if expired:
            m.check("warn", f"{len(expired)} profile(s) have an expired password", ", ".join(u["authorization_name"] for u in expired[:8]), "Reset or disable profiles that are no longer used.")
        if failed:
            m.check("warn", f"{len(failed)} profile(s) have failed sign-on attempts since the last good sign-on", ", ".join(f"{u['authorization_name']} ({u['sign_on_attempts_not_valid']})" for u in failed[:8]), "Check for guessing attempts in the audit journal.")
        stale = [u for u in users if (parse_ts(u.get("previous_signon")) or now) < now - timedelta(days=180) and u.get("previous_signon")]
        if stale:
            m.check("info", f"{len(stale)} profile(s) have not signed on for over 180 days", ", ".join(u["authorization_name"] for u in stale[:8]), "Disable unused profiles.")
        if n < 5:
            m.check("info", f"Only {n} profile(s) are visible to this user", "Listing all profiles needs *SECADM or *ALLOBJ authority.", "Sign in with an administrator profile for a full profile review.")
        m.table("users", "User profiles visible to your profile", users, "Passwords are never read.", None)
    m.table("sysvals", "Security system values", vals, "Compared with common hardening guidance. Your own policy comes first.")
    return m.d


# ------------------------------------------------------------------ network

INSECURE = {21: "FTP", 23: "Telnet", 25: "SMTP", 80: "HTTP", 110: "POP3", 143: "IMAP", 512: "rexec", 513: "rlogin", 514: "rsh", 8470: "database server (non-SSL)", 8471: "host server (non-SSL)", 8472: "host server (non-SSL)", 8473: "host server (non-SSL)", 8474: "host server (non-SSL)", 8475: "host server (non-SSL)", 8476: "host server (non-SSL)"}


@router.get("/network")
def network(db: Db = Depends(get_db)):
    m = Module("network", "Network and connections")
    r = par({
        "listen": Q(db, "an_listen", "SELECT LOCAL_PORT, LOCAL_PORT_NAME, LOCAL_ADDRESS, PROTOCOL, BIND_USER, NUMBER_OF_ASSOCIATED_JOBS FROM QSYS2.NETSTAT_INFO WHERE TCP_STATE = 'LISTEN' ORDER BY LOCAL_PORT", limit=150, ttl=60),
        "states": Q(db, "an_states", "SELECT TCP_STATE, COUNT(*) AS CONNECTIONS FROM QSYS2.NETSTAT_INFO WHERE PROTOCOL = 'TCP' GROUP BY TCP_STATE ORDER BY CONNECTIONS DESC", limit=20, ttl=60),
        "remote": Q(db, "an_remote", "SELECT REMOTE_ADDRESS, COUNT(*) AS CONNECTIONS, SUM(BYTES_SENT_REMOTELY) AS BYTES_OUT, SUM(BYTES_RECEIVED_LOCALLY) AS BYTES_IN FROM QSYS2.NETSTAT_INFO WHERE TCP_STATE = 'ESTABLISHED' GROUP BY REMOTE_ADDRESS ORDER BY CONNECTIONS DESC", limit=20, ttl=60),
        "ports": Q(db, "an_ports", "SELECT LOCAL_PORT, LOCAL_PORT_NAME, COUNT(*) AS CONNECTIONS, COUNT(DISTINCT REMOTE_ADDRESS) AS REMOTE_HOSTS FROM QSYS2.NETSTAT_INFO WHERE TCP_STATE = 'ESTABLISHED' GROUP BY LOCAL_PORT, LOCAL_PORT_NAME ORDER BY CONNECTIONS DESC", limit=20, ttl=60),
    })
    listen, states = rows_of(m, r["listen"], "Listening ports"), rows_of(m, r["states"], "Connection states")
    remote, ports = rows_of(m, r["remote"], "Remote addresses"), rows_of(m, r["ports"], "Ports in use")
    est = sum(num(s["connections"]) for s in states if s["tcp_state"] == "ESTABLISHED")
    m.kpi("Listening ports", len(listen))
    m.kpi("Established connections", int(est))
    m.kpi("Remote addresses", len(remote))
    waiting = sum(num(s["connections"]) for s in states if s["tcp_state"] in ("TIME_WAIT", "CLOSE_WAIT"))
    m.kpi("Closing connections", int(waiting), level="warn" if waiting > 500 else None)

    open_ports = [(int(num(x["local_port"])), x) for x in listen if num(x["local_port"]) in INSECURE]
    seen, uniq = set(), []
    for p, x in open_ports:
        if p not in seen:
            seen.add(p)
            uniq.append((p, x))
    m.check("warn" if uniq else "ok", f"{len(uniq)} service(s) listen without encryption" if uniq else "No unencrypted classic service is listening",
            ", ".join(f"{INSECURE[p]} ({p})" for p, _ in uniq[:8]),
            "Prefer the secure versions (SSH, SFTP, FTPS, telnet with SSL, host servers over SSL). Close what nobody needs (ENDTCPSVR)." if uniq else "")
    if remote and est:
        top = remote[0]
        share = num(top["connections"]) / est
        m.check("info" if share > 0.3 else "ok", f"{top['remote_address']} holds {share:.0%} of established connections ({top['connections']})",
                "", "A single client with a large share can be a connection leak or a busy gateway." if share > 0.3 else "")
    cw = [s for s in states if s["tcp_state"] == "CLOSE_WAIT" and num(s["connections"]) > 100]
    if cw:
        m.check("warn", f"{int(num(cw[0]['connections']))} connections are in CLOSE_WAIT", "The remote side closed, but a local application did not.", "Find the applications that leave sockets open (NETSTAT_JOB_INFO shows the job).")
    m.table("listen", "Listening services", listen, "Ports the system accepts connections on.")
    m.table("remote", "Busiest remote addresses", remote, "Established connections, with bytes in each direction.")
    m.table("ports", "Busiest local ports", ports)
    m.table("states", "Connections by TCP state", states)
    return m.d


# ------------------------------------------------------------------ reliability

def _next_run(row: dict) -> datetime | None:
    d = str(row.get("next_submission_date") or "")
    t = str(row.get("scheduled_time") or "00:00:00")
    for f in ("%y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(f"{d} {t}", f)
        except ValueError:
            continue
    return None


@router.get("/reliability")
def reliability(db: Db = Depends(get_db)):
    m = Module("reliability", "Reliability and scheduling")
    r = par({
        "sched": Q(db, "an_sched", "SELECT SCHEDULED_JOB_ENTRY_NUMBER, SCHEDULED_JOB_NAME, STATUS, FREQUENCY, SCHEDULED_DAYS, SCHEDULED_TIME, NEXT_SUBMISSION_DATE, LAST_SUCCESSFUL_SUBMISSION_TIMESTAMP, LAST_ATTEMPTED_SUBMISSION_STATUS, JOB_QUEUE_NAME, COMMAND_STRING FROM QSYS2.SCHEDULED_JOB_INFO ORDER BY SCHEDULED_JOB_ENTRY_NUMBER", limit=500, ttl=60),
        "jq": Q(db, "an_jq", "SELECT JOB_QUEUE_NAME, JOB_QUEUE_LIBRARY, JOB_QUEUE_STATUS, NUMBER_OF_JOBS, HELD_JOBS, RELEASED_JOBS, SUBSYSTEM_NAME, MAXIMUM_ACTIVE_JOBS FROM QSYS2.JOB_QUEUE_INFO WHERE NUMBER_OF_JOBS > 0 ORDER BY NUMBER_OF_JOBS DESC", limit=60, ttl=60),
        "queued": Q(db, "an_queued", "SELECT JOB_NAME, JOB_USER, JOB_QUEUE_NAME, JOB_QUEUE_LIBRARY, JOB_QUEUE_PRIORITY, JOB_ENTERED_SYSTEM_TIME FROM TABLE(QSYS2.JOB_INFO(JOB_STATUS_FILTER => '*JOBQ', JOB_USER_FILTER => '*ALL')) J ORDER BY JOB_ENTERED_SYSTEM_TIME", limit=40, ttl=60),
        "sbs": Q(db, "an_sbs", "SELECT SUBSYSTEM_DESCRIPTION, SUBSYSTEM_DESCRIPTION_LIBRARY, STATUS, CURRENT_ACTIVE_JOBS, MAXIMUM_ACTIVE_JOBS FROM QSYS2.SUBSYSTEM_INFO ORDER BY CURRENT_ACTIVE_JOBS DESC", limit=120, ttl=60),
        "outq": Q(db, "an_outq", "SELECT OUTPUT_QUEUE_NAME, OUTPUT_QUEUE_LIBRARY_NAME, NUMBER_OF_FILES, NUMBER_OF_WRITERS, OUTPUT_QUEUE_STATUS FROM QSYS2.OUTPUT_QUEUE_INFO WHERE NUMBER_OF_FILES > 0 ORDER BY NUMBER_OF_FILES DESC", limit=30, ttl=60),
        "now": ibmi_now(db),
    })
    sched, jq = rows_of(m, r["sched"], "Schedule"), rows_of(m, r["jq"], "Job queues")
    queued, sbs, outq = rows_of(m, r["queued"], "Queued jobs"), rows_of(m, r["sbs"], "Subsystems"), rows_of(m, r["outq"], "Output queues")

    now = r["now"] if isinstance(r["now"], datetime) else datetime.now()
    upcoming = []
    for s in sched:
        t = _next_run(s)
        if t and s.get("status") != "HELD" and now - timedelta(hours=1) <= t <= now + timedelta(hours=24):
            upcoming.append({"when": t.strftime("%Y-%m-%d %H:%M"), "in_hours": round((t - now).total_seconds() / 3600, 1), "name": s["scheduled_job_name"],
                             "entry": s["scheduled_job_entry_number"], "frequency": s["frequency"], "queue": s.get("job_queue_name"), "command": str(s.get("command_string") or "")[:80]})
    upcoming.sort(key=lambda x: x["when"])
    held = [s for s in sched if s.get("status") == "HELD"]
    failed = [s for s in sched if s.get("last_attempted_submission_status") not in (None, "", "SUCCESSFUL", "*SUCCESSFUL")]

    m.kpi("Schedule entries", len(sched))
    m.kpi("Held entries", len(held), level="warn" if held else None)
    m.kpi("Runs in next 24 h", len(upcoming))
    m.kpi("Jobs on queues", int(sum(num(q["number_of_jobs"]) for q in jq)))
    m.kpi("Spooled files waiting", int(sum(num(o["number_of_files"]) for o in outq)))

    m.check("warn" if held else "ok", f"{len(held)} schedule entr{'y is' if len(held) == 1 else 'ies are'} held" if held else "No schedule entry is held",
            ", ".join(h["scheduled_job_name"] for h in held[:6]), "A held entry does not run. Release it or remove it if it is obsolete (WRKJOBSCDE)." if held else "")
    m.check("fail" if failed else "ok", f"{len(failed)} schedule entr{'y' if len(failed) == 1 else 'ies'} failed on the last attempt" if failed else "The last submission of every entry succeeded",
            ", ".join(f"{f['scheduled_job_name']} ({f['last_attempted_submission_status']})" for f in failed[:5]), "Open the entry and check the job description, the user profile and the job queue." if failed else "")
    heldq = [q for q in jq if q["job_queue_status"] == "HELD" and num(q["number_of_jobs"]) > 0]
    m.check("warn" if heldq else "ok", f"{len(heldq)} job queue(s) are held with jobs waiting" if heldq else "No job queue is held with jobs waiting",
            ", ".join(f"{q['job_queue_library']}/{q['job_queue_name']} ({q['number_of_jobs']})" for q in heldq[:5]), "Release the queue (RLSJOBQ) if work should proceed." if heldq else "")
    orphan = [q for q in jq if not q.get("subsystem_name") and q["job_queue_status"] != "HELD"]
    m.check("warn" if orphan else "ok", f"{len(orphan)} job queue(s) with jobs have no subsystem to run them" if orphan else "Every job queue with jobs is served by a subsystem",
            ", ".join(f"{q['job_queue_library']}/{q['job_queue_name']} ({q['number_of_jobs']})" for q in orphan[:5]), "Add the queue to a subsystem (ADDJOBQE) or remove the jobs." if orphan else "")
    if queued:
        oldest = parse_ts(queued[0].get("job_entered_system_time"))
        if oldest and now - oldest > timedelta(hours=4):
            m.check("warn", f"The oldest queued job has waited {(now - oldest).total_seconds() / 3600:.0f} hours", f"{queued[0]['job_name']} on {queued[0]['job_queue_name']}", "Jobs waiting this long suggest a held queue, a full subsystem or a job limit.")
    full = [s for s in sbs if s.get("maximum_active_jobs") not in (None, "") and num(s["current_active_jobs"]) >= num(s["maximum_active_jobs"]) > 0]
    m.check("warn" if full else "ok", f"{len(full)} subsystem(s) are at their active job limit" if full else "No subsystem is at its active job limit",
            ", ".join(s["subsystem_description"] for s in full[:5]), "Raise the limit (CHGSBSD / CHGJOBQE) if jobs are waiting." if full else "")
    odd = [s for s in sbs if s.get("status") not in ("ACTIVE", "INACTIVE", None)]
    idle = sum(1 for s in sbs if s.get("status") == "INACTIVE")
    if odd:
        m.check("warn", f"{len(odd)} subsystem(s) are in an unusual state", ", ".join(f"{s['subsystem_description']} {s['status']}" for s in odd[:5]), "A subsystem that is ending or restricted stops its jobs. Check it was intended.")
    if idle:
        m.check("info", f"{idle} defined subsystem(s) are not running", "Normal for unused descriptions.", "")
    nowriter = [o for o in outq if num(o["number_of_files"]) >= 100 and num(o["number_of_writers"]) == 0]
    if nowriter:
        m.check("info", f"{len(nowriter)} output queue(s) hold 100+ files and have no writer", ", ".join(f"{o['output_queue_name']} ({o['number_of_files']})" for o in nowriter[:4]), "Old spooled output uses disk. Clean up what is no longer needed.")

    m.table("upcoming", "Scheduled runs in the next 24 hours", upcoming, "", {"kind": "sched", "field": "entry"})
    m.table("held", "Held schedule entries", held, "", {"kind": "sched", "field": "scheduled_job_entry_number"})
    m.table("queues", "Job queues with jobs", jq, "", {"kind": "jobq", "field": "job_queue_name", "second": "job_queue_library"})
    m.table("queued", "Oldest jobs waiting on a queue", queued, "", {"kind": "job", "field": "job_name"})
    m.table("outq", "Output queues with spooled files", outq, "", {"kind": "outq", "field": "output_queue_name", "second": "output_queue_library_name"})
    return m.d


# ------------------------------------------------------------------ messages

# Only ids whose meaning was confirmed from this system's own log text. Unknown ids simply have no explanation.
KNOWN = {
    "CPF1124": "A job started.",
    "CPF1164": "A job ended. The text carries the completion code. A code of 20 or more means it ended abnormally.",
    "CPF5140": "A work station session was stopped by a request from the device.",
    "CPF1397": "A subsystem varied off a work station for a user.",
    "CPA7090": "An inquiry message: an entry could not be written to a journal. It waits for a reply (C to cancel, R to retry).",
    "CPF7091": "A journal entry was not written. The reason code is in the message text.",
}


@router.get("/messages")
def messages(hours: int = Query(2, ge=1, le=6), db: Db = Depends(get_db)):
    """Trends in the system history log. It is slow to scan on a busy system, so keep the window short."""
    m = Module("messages", "System messages")
    src = f"TABLE(QSYS2.HISTORY_LOG_INFO(START_TIME => CURRENT TIMESTAMP - {int(hours)} HOURS)) H"
    r = par({
        "hourly": Q(db, "an_hourly", f"SELECT HOUR(MESSAGE_TIMESTAMP) AS HOUR_OF_DAY, COUNT(*) AS MESSAGES, SUM(CASE WHEN SEVERITY >= 40 THEN 1 ELSE 0 END) AS SEVERE FROM {src} GROUP BY HOUR(MESSAGE_TIMESTAMP) ORDER BY HOUR_OF_DAY", limit=30, ttl=180),
        "ids": Q(db, "an_msgids", f"SELECT MESSAGE_ID, COUNT(*) AS OCCURRENCES, MAX(SEVERITY) AS SEVERITY, MAX(MESSAGE_TIMESTAMP) AS LAST_SEEN, MIN(MESSAGE_TEXT) AS SAMPLE_TEXT FROM {src} WHERE SEVERITY >= 20 GROUP BY MESSAGE_ID ORDER BY OCCURRENCES DESC", limit=25, ttl=180),
        "users": Q(db, "an_msgusers", f"SELECT FROM_USER, COUNT(*) AS SEVERE_MESSAGES, COUNT(DISTINCT MESSAGE_ID) AS DISTINCT_IDS FROM {src} WHERE SEVERITY >= 40 GROUP BY FROM_USER ORDER BY SEVERE_MESSAGES DESC", limit=12, ttl=180),
    })
    hourly, ids, users = rows_of(m, r["hourly"], "Messages per hour"), rows_of(m, r["ids"], "Message ids"), rows_of(m, r["users"], "Senders")
    total = int(sum(num(h["messages"]) for h in hourly))
    severe = int(sum(num(h["severe"]) for h in hourly))
    m.kpi(f"Messages (last {hours} h)", total)
    m.kpi("Severity 40+", severe, level="warn" if severe > 500 else None)
    m.kpi("Distinct error ids", len(ids))

    for i in ids:
        i["meaning"] = KNOWN.get(str(i.get("message_id") or "").strip(), "")
    top = [i for i in ids if num(i["severity"]) >= 40][:5]
    m.check("warn" if severe > 500 else "info" if severe else "ok", f"{severe} messages of severity 40 or higher in {hours} h" if severe else "No severe messages in this window",
            "; ".join(f"{i['message_id'] or '(no id)'} x{i['occurrences']}" for i in top), "Start with the most frequent ids and the jobs that send them." if severe else "")
    for i in top[:3]:
        if i["meaning"]:
            m.check("info", f"{i['message_id']} x{i['occurrences']}: {i['meaning']}", str(i.get("sample_text") or "")[:160], "")
    spike = [h for h in hourly if total and num(h["messages"]) > 2.5 * (total / max(len(hourly), 1))]
    if spike:
        m.check("info", f"Message volume peaked at hour {spike[0]['hour_of_day']}", f"{spike[0]['messages']} messages against an average of {total / max(len(hourly), 1):,.0f}", "Compare with the schedule and batch windows.")
    m.table("hourly", "Messages per hour", hourly, "Hour of day, with the number of severity 40+ messages.")
    m.table("ids", "Most frequent error messages (severity 20+)", ids, "Click a row for the sample text.")
    m.table("users", "Who sends the most severe messages", users)
    return m.d


# ------------------------------------------------------------------ system profile and index

@router.get("/profile")
def system_profile(db: Db = Depends(get_db)):
    m = Module("profile", "System profile")
    r = par({
        "env": Q(db, "an_env", "SELECT * FROM SYSIBMADM.ENV_SYS_INFO", limit=1, ttl=600),
        "st": Q(db, "an_status2", "SELECT * FROM QSYS2.SYSTEM_STATUS_INFO", limit=1, ttl=30),
    })
    env, st = (rows_of(m, r["env"], "System information") or [{}])[0], (rows_of(m, r["st"], "System status") or [{}])[0]
    m.kpi("Operating system", f"{env.get('os_name', 'IBM i')} {env.get('os_version', '')}.{env.get('os_release', '')}".strip())
    m.kpi("Host", env.get("host_name") or "-")
    m.kpi("CPUs", env.get("configured_cpus") or "-")
    m.kpi("Memory", f"{num(env.get('total_memory')) / 1024:,.0f}", "GB")
    m.kpi("CPU in use", f"{num(st.get('elapsed_cpu_used')):.1f}", "%", level(num(st.get("elapsed_cpu_used")), 70, 90))
    m.kpi("Jobs in system", int(num(st.get("total_jobs_in_system"))))
    rel = f"{env.get('os_version', '')}.{env.get('os_release', '')}"
    try:
        major = float(rel)
    except ValueError:
        major = 0
    if major and major < 7.4:
        m.check("warn", f"IBM i {rel} is old", "Releases before 7.4 are out of support or close to it.", "Plan an upgrade. Several IBM i services used here need 7.3 or later.")
    elif major:
        m.check("ok", f"IBM i {rel}")
    m.table("status", "System status", [{"field": k, "value": v} for k, v in st.items() if v not in (None, "")], "", None)
    return m.d


MODULES: dict[str, Callable] = {
    "profile": system_profile, "workload": workload, "storage": storage, "database": database,
    "security": security, "network": network, "reliability": reliability, "messages": messages,
}


@router.get("")
def index():
    return {"modules": [{"module": k, "title": fn.__name__.replace("_", " ").title()} for k, fn in MODULES.items()]}


def scorecard(d: dict) -> dict:
    """Roll one module up to a status: fail beats warn beats ok."""
    c = d["checks"]
    fails, warns = sum(x["status"] == "fail" for x in c), sum(x["status"] == "warn" for x in c)
    return {"module": d["module"], "title": d["title"], "fail": fails, "warn": warns, "ok": sum(x["status"] == "ok" for x in c), "info": sum(x["status"] == "info" for x in c),
            "status": "fail" if fails else "warn" if warns else "ok", "warnings": len(d["warnings"])}
