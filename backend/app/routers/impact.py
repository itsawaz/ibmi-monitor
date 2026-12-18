"""Impact analysis: file / field / object / program where-used.

Sources
- Db2 for i catalog (QSYS2.SYSTABLES, SYSCOLUMNS, SYSVIEWDEP, SYSINDEXES, SYSTRIGGERS, ...)
  for file structure and database dependencies (logicals, views, indexes, triggers, FKs).
- A DSPPGMREF output file (QADSPPGM format) for program -> object references.
  IBM i has no SQL service for these, so a scheduled job on the IBM i fills it (see README).
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from ..config import Settings
from ..db import Db, QueryError, get_db, get_session_settings

router = APIRouter(prefix="/api/impact", tags=["impact"])

SYSTEM_SCHEMAS = ("QSYS", "QSYS2", "SYSIBM", "SYSIBMADM", "SYSTOOLS", "SYSPROC", "SYSCAT")
FILE_USAGE = {
    0: "Not available", 1: "Input", 2: "Output", 3: "Input/Output", 4: "Update",
    5: "Input/Update", 6: "Output/Update", 7: "Input/Output/Update", 8: "Not specified",
}
MAX_PAIRS = 100


def like(value: str) -> str:
    """User text -> LIKE pattern. `*` is the wildcard, everything else is literal."""
    v = value.strip().upper()
    v = v.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%")
    return v.replace("*", "%")


def _q(db: Db, key: str, sql: str, params: list, limit: int | None = None, ttl: int | None = None):
    try:
        return db.query(key, sql, params, limit=limit, ttl=ttl)
    except QueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


def _opt(db: Db, key: str, sql: str, params: list, warnings: list, limit: int | None = None):
    """Optional section: a failure becomes a warning instead of failing the request."""
    try:
        return db.query(key, sql, params, limit=limit)
    except QueryError as exc:
        warnings.append(str(exc))
        return []


def _decorate(rows: list[dict]) -> list[dict]:
    for r in rows:
        code = r.get("file_usage_code")
        r["file_usage"] = FILE_USAGE.get(int(code), "") if code is not None and r.get("object_type") == "*FILE" else ""
    return rows


# --------------------------------------------------------------------------- program references

def _pgmref_sql(tbl: str, where: str) -> str:
    return (
        "SELECT WHLIB AS PROGRAM_LIBRARY, WHPNAM AS PROGRAM, WHSPKG AS PROGRAM_TYPE, "
        "WHTEXT AS PROGRAM_TEXT, WHFNAM AS REFERENCED_OBJECT, WHLNAM AS REFERENCED_LIBRARY, "
        "WHOTYP AS OBJECT_TYPE, WHFUSG AS FILE_USAGE_CODE, WHRFNM AS RECORD_FORMAT "
        f"FROM {tbl} WHERE {where} ORDER BY WHLIB, WHPNAM"
    )


NO_DATA = "Program usage is not available yet: no program reference data is selected."


def _unreadable(s: Settings) -> str:
    return f"Program usage is not available: the table {s.pgmref_table} cannot be read."


def programs_referencing(db: Db, s: Settings, pairs: list[tuple[str, str]], warnings: list,
                         object_type: str = "", limit: int | None = None) -> list[dict]:
    """Programs that reference any of the (library, object) pairs."""
    if not pairs:
        return []
    if not s.pgmref_table:
        warnings.append(NO_DATA)
        return []
    pairs = pairs[:MAX_PAIRS]
    cond = " OR ".join(["(RTRIM(WHFNAM) LIKE ? ESCAPE '\\' AND RTRIM(WHLNAM) LIKE ? ESCAPE '\\')"] * len(pairs))
    params: list = []
    for lib, name in pairs:
        params += [like(name), like(lib) if lib else "%"]
    where = f"({cond})"
    if object_type:
        where += " AND WHOTYP = ?"
        params.append(object_type.upper() if object_type.startswith("*") else "*" + object_type.upper())
    try:
        return _decorate(db.query("programs_using", _pgmref_sql(s.pgmref_table, where), params, limit=limit))
    except QueryError:
        warnings.append(_unreadable(s))
        return []


@router.get("/status")
def status(db: Db = Depends(get_db), s: Settings = Depends(get_session_settings)):
    """Is program usage data available? Impact analysis of everything else works without it."""
    if not s.pgmref_table:
        return {"pgmref_available": False, "table": "", "reason": "none"}
    sql = f"SELECT MAX(WHDTTM) AS LAST_REFRESHED, COUNT(*) AS REFERENCE_ROWS FROM {s.pgmref_table}"
    try:
        rows = db.query("pgmref_status", sql, [], ttl=300)
        return {"pgmref_available": True, **(rows[0] if rows else {}), "table": s.pgmref_table}
    except QueryError:
        return {"pgmref_available": False, "table": s.pgmref_table, "reason": "unreadable"}


@router.get("/sources")
def sources(db: Db = Depends(get_db), s: Settings = Depends(get_session_settings)):
    """Find DSPPGMREF output tables this user can read, by their columns, so nobody has to know where one lives."""
    sql = (
        "SELECT C.SYSTEM_TABLE_SCHEMA AS LIBRARY, C.SYSTEM_TABLE_NAME AS TABLE_NAME, MAX(T.TABLE_TEXT) AS TABLE_TEXT "
        "FROM QSYS2.SYSCOLUMNS C JOIN QSYS2.SYSTABLES T ON T.SYSTEM_TABLE_SCHEMA = C.SYSTEM_TABLE_SCHEMA "
        "AND T.SYSTEM_TABLE_NAME = C.SYSTEM_TABLE_NAME "
        "WHERE C.SYSTEM_COLUMN_NAME IN ('WHLIB','WHPNAM','WHFNAM','WHLNAM','WHFUSG','WHOTYP') "
        "AND C.SYSTEM_TABLE_SCHEMA <> 'QSYS' AND T.TABLE_TYPE = 'P' "
        "GROUP BY C.SYSTEM_TABLE_SCHEMA, C.SYSTEM_TABLE_NAME HAVING COUNT(*) = 6 "
        "ORDER BY CASE WHEN UPPER(RTRIM(C.SYSTEM_TABLE_SCHEMA)) LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END, C.SYSTEM_TABLE_SCHEMA, C.SYSTEM_TABLE_NAME"
    )
    me = (s.ibmi_user or "").upper()
    rows = _q(db, "pgmref_sources", sql, [like(me) + "%" if me else "%"], limit=300, ttl=300)
    for r in rows:
        r["table"] = f"{r['library']}.{r['table_name']}"
        r["yours"] = bool(me) and str(r["library"]).startswith(me)
        r["selected"] = r["table"] == s.pgmref_table
    rows.sort(key=lambda r: (not r["selected"], not r["yours"], r["table"]))
    return {"rows": rows, "selected": s.pgmref_table}


# --------------------------------------------------------------------------- files

@router.get("/files")
def search_files(
    name: str = Query(..., min_length=1, max_length=128),
    library: str = Query("", max_length=128),
    db: Db = Depends(get_db),
):
    params = [like(name), like(name)]
    where = "(UPPER(RTRIM(TABLE_NAME)) LIKE ? ESCAPE '\\' OR UPPER(RTRIM(SYSTEM_TABLE_NAME)) LIKE ? ESCAPE '\\')"
    if library:
        where += " AND UPPER(RTRIM(SYSTEM_TABLE_SCHEMA)) LIKE ? ESCAPE '\\'"
        params.append(like(library))
    sql = (
        "SELECT TABLE_SCHEMA, TABLE_NAME, SYSTEM_TABLE_SCHEMA, SYSTEM_TABLE_NAME, TABLE_TYPE, "
        "FILE_TYPE, TABLE_TEXT, LAST_ALTERED_TIMESTAMP FROM QSYS2.SYSTABLES "
        f"WHERE {where} ORDER BY SYSTEM_TABLE_SCHEMA, SYSTEM_TABLE_NAME"
    )
    return {"rows": _q(db, "file_lookup", sql, params, limit=200)}


@router.get("/files/detail")
def file_detail(
    library: str = Query(..., min_length=1, max_length=128, description="System library"),
    name: str = Query(..., min_length=1, max_length=128, description="System file name"),
    db: Db = Depends(get_db),
    s: Settings = Depends(get_session_settings),
):
    lib, nm = library.strip().upper(), name.strip().upper()
    warnings: list[str] = []

    found = _q(db, "file_lookup", (
        "SELECT TABLE_SCHEMA, TABLE_NAME, SYSTEM_TABLE_SCHEMA, SYSTEM_TABLE_NAME, TABLE_TYPE, "
        "FILE_TYPE, TABLE_TEXT, LAST_ALTERED_TIMESTAMP FROM QSYS2.SYSTABLES "
        "WHERE SYSTEM_TABLE_SCHEMA = ? AND SYSTEM_TABLE_NAME = ?"), [lib, nm])
    if not found:  # the caller may have used the SQL (long) name instead of the system name
        found = _q(db, "file_lookup", (
            "SELECT TABLE_SCHEMA, TABLE_NAME, SYSTEM_TABLE_SCHEMA, SYSTEM_TABLE_NAME, TABLE_TYPE, "
            "FILE_TYPE, TABLE_TEXT, LAST_ALTERED_TIMESTAMP FROM QSYS2.SYSTABLES "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?"), [lib, nm])
    if not found:
        raise HTTPException(status_code=404, detail=f"File {lib}/{nm} not found or not authorized")
    f = found[0]
    lib, nm = f["system_table_schema"], f["system_table_name"]
    sql_schema, sql_name = f["table_schema"], f["table_name"]

    columns = _opt(db, "file_columns", (
        "SELECT COLUMN_NAME, SYSTEM_COLUMN_NAME, ORDINAL_POSITION, DATA_TYPE, LENGTH, NUMERIC_SCALE, "
        "IS_NULLABLE, COLUMN_TEXT, COLUMN_HEADING FROM QSYS2.SYSCOLUMNS "
        "WHERE SYSTEM_TABLE_SCHEMA = ? AND SYSTEM_TABLE_NAME = ? ORDER BY ORDINAL_POSITION"),
        [lib, nm], warnings)

    views = _opt(db, "file_views", (
        "SELECT VIEW_SCHEMA AS DEPENDENT_SCHEMA, VIEW_NAME AS DEPENDENT_NAME, "
        "SYSTEM_VIEW_NAME AS SYSTEM_DEPENDENT_NAME FROM QSYS2.SYSVIEWDEP "
        "WHERE SYSTEM_TABLE_SCHEMA = ? AND SYSTEM_TABLE_NAME = ? ORDER BY VIEW_SCHEMA, VIEW_NAME"),
        [lib, nm], warnings)

    indexes = _opt(db, "file_indexes", (
        "SELECT INDEX_SCHEMA, INDEX_NAME, SYSTEM_INDEX_NAME, IS_UNIQUE FROM QSYS2.SYSINDEXES "
        "WHERE SYSTEM_TABLE_SCHEMA = ? AND SYSTEM_TABLE_NAME = ? ORDER BY INDEX_SCHEMA, INDEX_NAME"),
        [lib, nm], warnings)

    triggers = _opt(db, "file_triggers", (
        "SELECT TRIGGER_SCHEMA, TRIGGER_NAME, EVENT_MANIPULATION, ACTION_TIMING FROM QSYS2.SYSTRIGGERS "
        "WHERE EVENT_OBJECT_SCHEMA = ? AND EVENT_OBJECT_TABLE = ?"), [sql_schema, sql_name], warnings)

    # Foreign keys in other tables that point at this table
    fks = _opt(db, "file_fks", (
        "SELECT FK.CONSTRAINT_SCHEMA, FK.CONSTRAINT_NAME, FK.TABLE_SCHEMA AS CHILD_SCHEMA, "
        "FK.TABLE_NAME AS CHILD_TABLE, PK.CONSTRAINT_NAME AS PARENT_CONSTRAINT "
        "FROM QSYS2.SYSREFCST R "
        "JOIN QSYS2.SYSCST PK ON PK.CONSTRAINT_SCHEMA = R.UNIQUE_CONSTRAINT_SCHEMA "
        "AND PK.CONSTRAINT_NAME = R.UNIQUE_CONSTRAINT_NAME "
        "JOIN QSYS2.SYSCST FK ON FK.CONSTRAINT_SCHEMA = R.CONSTRAINT_SCHEMA "
        "AND FK.CONSTRAINT_NAME = R.CONSTRAINT_NAME "
        "WHERE PK.TABLE_SCHEMA = ? AND PK.TABLE_NAME = ?"), [sql_schema, sql_name], warnings)

    routines = _opt(db, "file_routines", (
        "SELECT SPECIFIC_SCHEMA AS ROUTINE_SCHEMA, SPECIFIC_NAME AS ROUTINE_NAME, OBJECT_TYPE "
        "FROM QSYS2.SYSROUTINEDEP "
        "WHERE OBJECT_SCHEMA = ? AND OBJECT_NAME = ?"), [sql_schema, sql_name], warnings)

    # Programs using the file directly or through any logical/view/index built over it
    pairs = [(lib, nm)]
    pairs += [(v["dependent_schema"], v["system_dependent_name"] or v["dependent_name"]) for v in views]
    pairs += [(i["index_schema"], i["system_index_name"] or i["index_name"]) for i in indexes]
    programs = programs_referencing(db, s, pairs, warnings, "*FILE", limit=s.max_rows)
    direct = {nm}
    for p in programs:
        p["access"] = "direct" if p["referenced_object"] in direct else "via " + p["referenced_object"]

    return {
        "file": f, "columns": columns, "views": views, "indexes": indexes, "triggers": triggers,
        "foreign_keys": fks, "routines": routines, "programs": programs, "warnings": warnings,
        "truncated_pairs": len(pairs) > MAX_PAIRS,
    }


# --------------------------------------------------------------------------- fields

@router.get("/fields")
def search_fields(
    name: str = Query(..., min_length=1, max_length=128),
    library: str = Query("", max_length=128),
    include_programs: bool = False,
    db: Db = Depends(get_db),
    s: Settings = Depends(get_session_settings),
):
    """Which files contain this field, and (optionally) which programs use those files."""
    pat = like(name)
    where = ["(UPPER(RTRIM(C.COLUMN_NAME)) LIKE ? ESCAPE '\\' OR UPPER(RTRIM(C.SYSTEM_COLUMN_NAME)) LIKE ? ESCAPE '\\')"]
    params: list = [pat, pat]
    if library:
        where.append("UPPER(RTRIM(C.SYSTEM_TABLE_SCHEMA)) LIKE ? ESCAPE '\\'")
        params.append(like(library))
    else:
        where.append("C.SYSTEM_TABLE_SCHEMA NOT IN (%s)" % ",".join("?" * len(SYSTEM_SCHEMAS)))
        params += list(SYSTEM_SCHEMAS)
    sql = (
        "SELECT C.COLUMN_NAME, C.SYSTEM_COLUMN_NAME, C.TABLE_SCHEMA, C.TABLE_NAME, "
        "C.SYSTEM_TABLE_SCHEMA, C.SYSTEM_TABLE_NAME, T.TABLE_TYPE, C.DATA_TYPE, C.LENGTH, "
        "C.NUMERIC_SCALE, C.COLUMN_TEXT FROM QSYS2.SYSCOLUMNS C "
        "JOIN QSYS2.SYSTABLES T ON T.SYSTEM_TABLE_SCHEMA = C.SYSTEM_TABLE_SCHEMA "
        "AND T.SYSTEM_TABLE_NAME = C.SYSTEM_TABLE_NAME "
        f"WHERE {' AND '.join(where)} ORDER BY C.SYSTEM_TABLE_SCHEMA, C.SYSTEM_TABLE_NAME, C.COLUMN_NAME"
    )
    fields = _q(db, "field_search", sql, params, limit=500)

    warnings: list[str] = []
    programs: list[dict] = []
    if include_programs and fields:
        pairs = list({(r["system_table_schema"], r["system_table_name"]) for r in fields})
        programs = programs_referencing(db, s, pairs, warnings, "*FILE", limit=s.max_rows)
    return {
        "fields": fields, "programs": programs, "warnings": warnings,
        "note": "Programs are those using a file that contains the field. "
                "DSPPGMREF does not record which individual fields a program touches.",
    }


# --------------------------------------------------------------------------- objects & programs

@router.get("/objects/where-used")
def object_where_used(
    name: str = Query(..., min_length=1, max_length=128),
    library: str = Query("", max_length=128),
    type: str = Query("", max_length=10, description="e.g. *FILE, *PGM, *SRVPGM, *DTAARA"),
    db: Db = Depends(get_db),
    s: Settings = Depends(get_session_settings),
):
    warnings: list[str] = []
    programs = programs_referencing(db, s, [(library, name)], warnings, type, limit=s.max_rows)
    bound: list[dict] = []
    if not type or type.upper() in ("*SRVPGM", "SRVPGM"):
        bound = _opt(db, "srvpgm_bound", (
            "SELECT PROGRAM_LIBRARY, PROGRAM_NAME, OBJECT_TYPE, BOUND_SERVICE_PROGRAM_LIBRARY, "
            "BOUND_SERVICE_PROGRAM FROM QSYS2.BOUND_SRVPGM_INFO "
            "WHERE RTRIM(BOUND_SERVICE_PROGRAM) LIKE ? ESCAPE '\\' AND RTRIM(BOUND_SERVICE_PROGRAM_LIBRARY) LIKE ? ESCAPE '\\' "
            "ORDER BY PROGRAM_LIBRARY, PROGRAM_NAME"),
            [like(name), like(library) if library else "%"], warnings, limit=s.max_rows)
    return {"programs": programs, "bound_by": bound, "warnings": warnings}


@router.get("/programs/references")
def program_references(
    name: str = Query(..., min_length=1, max_length=128),
    library: str = Query("", max_length=128),
    db: Db = Depends(get_db),
    s: Settings = Depends(get_session_settings),
):
    """Forward direction: what does this program use?"""
    where = "RTRIM(WHPNAM) LIKE ? ESCAPE '\\'"
    params: list = [like(name)]
    if library:
        where += " AND RTRIM(WHLIB) LIKE ? ESCAPE '\\'"
        params.append(like(library))
    if not s.pgmref_table:
        return {"rows": [], "warnings": [NO_DATA]}
    try:
        rows = db.query("program_refs", _pgmref_sql(s.pgmref_table, where), params, limit=s.max_rows)
    except QueryError:
        return {"rows": [], "warnings": [_unreadable(s)]}
    return {"rows": _decorate(rows), "warnings": []}
