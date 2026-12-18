"""Builds the compact data summaries that are sent to Gemini, using the same queries the screens use.

Every list is capped and long text is trimmed, so a brief stays small (a few thousand tokens) and the free-tier
token limits are not a problem. Only data the signed-in user could already see is included.
"""
import json
from typing import Any

from fastapi import HTTPException

from .config import Settings
from .db import Db
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from .routers import analysis, dashboard, impact, jobs, ops

MAX_CHARS = 48_000


def _pick(row: dict | None, keys: list[str]) -> dict:
    return {k: row[k] for k in keys if row and row.get(k) not in (None, "")}


def _trim(v: Any, n: int) -> Any:
    return v[:n] + "…" if isinstance(v, str) and len(v) > n else v


def _safe(fn, note: str, notes: list[str]):
    """Run one section. Missing authority or a failed query becomes a note instead of failing the analysis."""
    try:
        return fn()
    except HTTPException as exc:
        notes.append(f"{note}: {str(exc.detail)[:160]}")
    except Exception as exc:
        notes.append(f"{note}: {str(exc)[:160]}")
    return None


def system_brief(db: Db) -> dict:
    s: Settings = db.s
    notes: list[str] = []
    summ = _safe(lambda: dashboard.summary(db), "system summary", notes) or {}
    sysd = summ.get("system") or {}
    findings = _safe(lambda: ops.findings(db, s), "findings", notes) or {"findings": [], "counts": {}}
    subs = (_safe(lambda: dashboard.subsystems(db), "subsystems", notes) or {}).get("rows", [])
    jq = (_safe(lambda: dashboard.job_queues(db), "job queues", notes) or {}).get("rows", [])
    sched = (_safe(lambda: ops.schedule(db), "schedule", notes) or {}).get("rows", [])
    outq = (_safe(lambda: ops.outq_list(db), "output queues", notes) or {}).get("rows", [])
    job_cols = ["job_name", "authorization_name", "subsystem", "job_type", "function", "job_status", "cpu_time", "temporary_storage"]
    return {
        "system_status": _pick(sysd, [
            "elapsed_time", "configured_cpus", "elapsed_cpu_used", "system_asp_used", "main_storage_size",
            "current_temporary_storage", "maximum_temporary_storage_used", "total_jobs_in_system", "active_jobs_in_system",
            "jobs_signed_on", "batch_running", "batch_waiting_to_run", "batch_message_wait", "batch_held_on_jobq",
            "batch_on_held_jobq", "batch_print_waiting"]),
        "units": "cpu_time is milliseconds, storage fields are MB (main_storage_size is KB), elapsed_time is minutes",
        "job_status_counts": summ.get("job_status_counts", [])[:15],
        "jobs_in_msgw": [_pick(r, job_cols) for r in summ.get("msgw_jobs", [])[:15]],
        "top_cpu_jobs": [_pick(r, job_cols) for r in summ.get("top_cpu_jobs", [])[:8]],
        "automatic_findings": {"counts": findings.get("counts"), "items": [
            {k: _trim(f.get(k), 240) for k in ("level", "category", "title", "detail")} for f in findings["findings"][:30]]},
        "subsystems_not_active_or_busiest": [
            _pick(r, ["subsystem_description", "status", "current_active_jobs", "maximum_active_jobs"])
            for r in sorted(subs, key=lambda r: (r.get("status") == "ACTIVE", -(r.get("current_active_jobs") or 0)))[:12]],
        "held_job_queues_with_jobs": [
            _pick(r, ["job_queue_name", "job_queue_library", "job_queue_status", "number_of_jobs", "subsystem_name"])
            for r in jq if r.get("job_queue_status") == "HELD" and (r.get("number_of_jobs") or 0) > 0][:12],
        "output_queues_largest": [
            _pick(r, ["output_queue_name", "number_of_files", "number_of_writers", "output_queue_status"]) for r in outq[:6]],
        "schedule_entries_held": [
            _pick(r, ["scheduled_job_name", "status", "frequency", "scheduled_time", "next_submission_date"])
            for r in sched if r.get("status") == "HELD"][:12],
        "schedule_total": len(sched),
        "notes": notes,
    }


def job_brief(db: Db, job: str) -> dict:
    notes: list[str] = []
    info = _safe(lambda: jobs.info(job, db), "job attributes", notes) or {}
    j = info.get("job")
    log = _safe(lambda: jobs.job_log(job, 0, "", True, 70, db), "job log", notes)
    locks = _safe(lambda: jobs.locks(job, db), "locks", notes)
    stack = _safe(lambda: jobs.stack(job, db), "call stack", notes)
    files = _safe(lambda: jobs.open_files(job, db), "open files", notes)
    entries = []
    for r in (log or {}).get("rows", []):
        e = {"time": str(r.get("message_timestamp"))[:19], "id": r.get("message_id"), "severity": r.get("severity"),
             "from": "/".join(str(x) for x in (r.get("from_library"), r.get("from_program"), r.get("from_procedure")) if x),
             "text": _trim(r.get("message_text"), 240)}
        if (r.get("severity") or 0) >= 30 and r.get("message_second_level_text"):
            e["detail"] = _trim(r["message_second_level_text"], 320)
        entries.append(e)
    return {
        "job": job,
        "attributes": _pick(j, [
            "job_status", "subsystem", "job_type", "function", "authorization_name", "run_priority", "cpu_time",
            "elapsed_time", "temporary_storage", "peak_temporary_storage", "total_disk_io_count", "thread_count",
            "database_lock_waits", "database_lock_wait_time", "non_database_lock_waits", "non_database_lock_wait_time",
            "internal_machine_lock_waits", "job_active_time", "job_entered_system_time", "job_queue", "job_description",
            "pool_name", "end_status", "job_end_reason", "sql_statement_text", "sql_statement_status"]),
        "not_active": info.get("source") == "job_info",
        "job_log_newest_first": entries,
        "locks_held_or_waited": [_pick(r, ["object_library", "object_name", "object_type", "lock_state", "lock_status", "lock_scope"]) for r in (locks or {}).get("rows", [])[:20]],
        "call_stack_top_first": [_pick(r, ["program_library_name", "program_name", "module_name", "procedure_name", "statement_identifiers"]) for r in (stack or {}).get("rows", [])[:15]],
        "open_files": [_pick(r, ["library_name", "file_name", "open_option", "read_count", "write_count"]) for r in (files or {}).get("rows", [])[:15]],
        "units": "cpu_time is milliseconds, storage is MB, elapsed_time is seconds",
        "notes": notes,
    }


def _progs(rows: list[dict], n: int = 30) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        k = (r.get("program_library"), r.get("program"))
        if k in seen:
            continue
        seen.add(k)
        out.append(_pick(r, ["program_library", "program", "program_text", "file_usage", "access", "referenced_object", "object_type"]))
        if len(out) >= n:
            break
    return out


def file_brief(db: Db, library: str, name: str) -> dict:
    d = impact.file_detail(library, name, db, db.s)
    f = d["file"]
    return {
        "object": _pick(f, ["system_table_schema", "system_table_name", "table_type", "table_text"]),
        "fields": [_pick(c, ["column_name", "data_type", "length", "numeric_scale", "column_text"]) for c in d["columns"][:60]],
        "field_count": len(d["columns"]),
        "programs_using_it_total": len({(r.get("program_library"), r.get("program")) for r in d["programs"]}),
        "programs_using_it": _progs(d["programs"]),
        "logicals_and_views": [_pick(v, ["dependent_schema", "dependent_name"]) for v in d["views"][:30]],
        "indexes": [_pick(v, ["index_schema", "index_name"]) for v in d["indexes"][:15]],
        "triggers": [_pick(v, ["trigger_schema", "trigger_name", "event_manipulation", "action_timing"]) for v in d["triggers"][:15]],
        "foreign_keys_from_other_tables": [_pick(v, ["child_schema", "child_table"]) for v in d["foreign_keys"][:15]],
        "sql_routines": [_pick(v, ["routine_schema", "routine_name"]) for v in d["routines"][:15]],
        "notes": d["warnings"][:3],
    }


def field_brief(db: Db, name: str, library: str) -> dict:
    d = impact.search_fields(name, library, True, db, db.s)
    return {
        "field": name,
        "files_containing_it_total": len(d["fields"]),
        "files": [_pick(r, ["system_table_schema", "system_table_name", "table_type", "data_type", "length", "numeric_scale", "column_text"]) for r in d["fields"][:40]],
        "programs_using_those_files_total": len({(r.get("program_library"), r.get("program")) for r in d["programs"]}),
        "programs": _progs(d["programs"]),
        "limitation": d["note"],
        "notes": d["warnings"][:3],
    }


def object_brief(db: Db, name: str, library: str, otype: str) -> dict:
    d = impact.object_where_used(name, library, otype, db, db.s)
    return {
        "object": {"name": name, "library": library, "type": otype},
        "programs_referencing_total": len({(r.get("program_library"), r.get("program")) for r in d["programs"]}),
        "programs": _progs(d["programs"]),
        "programs_bound_to_service_program": [_pick(b, ["program_library", "program_name", "object_type"]) for b in d["bound_by"][:30]],
        "notes": d["warnings"][:3],
    }


def program_brief(db: Db, name: str, library: str) -> dict:
    d = impact.program_references(name, library, db, db.s)
    return {
        "program": {"name": name, "library": library},
        "objects_used": [_pick(r, ["referenced_library", "referenced_object", "object_type", "file_usage"]) for r in d["rows"][:80]],
        "total": len(d["rows"]),
    }


def dump(brief: dict) -> str:
    text = json.dumps(brief, default=str, separators=(",", ":"))
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + '..."truncated"'


def _slim_rows(rows: list[dict], n: int = 6, keys: int = 9) -> list[dict]:
    out = []
    for r in rows[:n]:
        out.append({k: _trim(v, 90) for k, v in list(r.items()) if v not in (None, "")}.copy())
        out[-1] = dict(list(out[-1].items())[:keys])
    return out


def _slim_module(d: dict) -> dict:
    return {
        "kpis": {k["label"]: f"{k['value']}{k['unit']}" for k in d["kpis"]},
        "checks": [{"status": c["status"], "finding": c["title"], "detail": _trim(c["detail"], 260), "suggested_action": _trim(c["recommendation"], 200)} for c in d["checks"]],
        "tables": {t["title"]: {"rows_total": len(t["rows"]), "top_rows": _slim_rows(t["rows"])} for t in d["tables"] if t["rows"] and t["key"] not in ("status",)},
        "data_gaps": d["warnings"],
    }


def report_brief(db: Db, library: str = "") -> dict:
    """Everything the deep analysis knows, in one compact document, for the written report."""
    s: Settings = db.s
    fns = {
        "profile": lambda: analysis.system_profile(db=db),
        "workload": lambda: analysis.workload(db=db),
        "storage": lambda: analysis.storage(library=library, db=db),
        "database": lambda: analysis.database(library=library, db=db),
        "security": lambda: analysis.security(db=db),
        "network": lambda: analysis.network(db=db),
        "reliability": lambda: analysis.reliability(db=db),
        "messages": lambda: analysis.messages(hours=2, db=db),
    }
    notes: list[str] = []
    mods: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {k: ex.submit(fn) for k, fn in fns.items()}
        for k, f in futs.items():
            try:
                mods[k] = _slim_module(f.result())
            except Exception as exc:
                notes.append(f"{k} could not be analysed: {str(exc)[:140]}")
    findings = _safe(lambda: ops.findings(db, s), "findings", notes) or {"findings": [], "counts": {}}
    return {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "system": s.ibmi_host or "sample data",
        "signed_in_as": (s.ibmi_user or "demo").upper(),
        "scope_note": f"Storage and database sections look at libraries like {library or (s.ibmi_user or '').upper() + '*'}. The history log window is 2 hours.",
        "units": "cpu_ms is milliseconds of CPU; storage is MB unless a unit is shown",
        "scorecard": {k: analysis.scorecard({"module": k, "title": k, "checks": [{"status": c["status"]} for c in v["checks"]], "warnings": v["data_gaps"]}) for k, v in mods.items()},
        "automatic_findings": {"counts": findings.get("counts"), "items": [{k: _trim(f.get(k), 200) for k in ("level", "category", "title")} for f in findings["findings"][:25]]},
        "modules": mods,
        "notes": notes,
    }


def module_brief(db: Db, name: str, library: str = "") -> dict:
    fns = {
        "profile": lambda: analysis.system_profile(db=db), "workload": lambda: analysis.workload(db=db),
        "storage": lambda: analysis.storage(library=library, db=db), "database": lambda: analysis.database(library=library, db=db),
        "security": lambda: analysis.security(db=db), "network": lambda: analysis.network(db=db),
        "reliability": lambda: analysis.reliability(db=db), "messages": lambda: analysis.messages(hours=2, db=db),
    }
    if name not in fns:
        raise HTTPException(status_code=422, detail=f"Unknown area: {name}")
    return {"area": name, "generated": datetime.now().strftime("%Y-%m-%d %H:%M"), **_slim_module(fns[name]())}
