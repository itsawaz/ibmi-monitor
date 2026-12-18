"""Live check of every API endpoint against a real IBM i.

Usage (credentials come from the environment and are never stored):
    IBMI_CHECK_USER=MYUSER IBMI_CHECK_PASS=secret IBMI_CHECK_HOST=pub400.com python scripts/live_check.py [--ai]

It signs in through the real /api/session/login, discovers a job, subsystem, queue and file to use as test
subjects, calls each endpoint, and prints a table of status, time, size and warnings. Exit code 1 if anything failed.
"""
import os
import sys
import time
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

USER, PASS = os.environ.get("IBMI_CHECK_USER"), os.environ.get("IBMI_CHECK_PASS")
HOST = os.environ.get("IBMI_CHECK_HOST", "pub400.com")
WITH_AI = "--ai" in sys.argv
if not USER or not PASS:
    sys.exit("Set IBMI_CHECK_USER and IBMI_CHECK_PASS")

results: list[tuple[str, str, float, str]] = []


def size(j) -> str:
    if isinstance(j, dict):
        parts = [f"{k}={len(v)}" for k, v in j.items() if isinstance(v, list)]
        return " ".join(parts[:5]) or ("ok" if j else "empty")
    return str(type(j).__name__)


def check(c: TestClient, label: str, method: str, url: str, expect=(200,), **kw):
    t = time.time()
    try:
        r = c.request(method, url, **kw)
        dt = time.time() - t
        ok = r.status_code in expect
        try:
            j = r.json()
        except Exception:
            j = None
        note = ""
        if isinstance(j, dict):
            if j.get("detail"):
                note = str(j["detail"])[:90]
            elif j.get("warnings"):
                note = "warn: " + str(j["warnings"][0])[:80]
        results.append(("PASS" if ok else "FAIL", label, dt, f"{r.status_code} {size(j) if ok else ''} {note}".strip()))
        return j if ok else None
    except Exception as exc:
        results.append(("FAIL", label, time.time() - t, f"exception {exc}"[:110]))
        return None


with TestClient(app, base_url="http://localhost") as c:
    check(c, "session (signed out)", "GET", "/api/session")
    check(c, "data requires sign-in", "GET", "/api/dashboard/summary", expect=(401,))
    check(c, "wrong password refused", "POST", "/api/session/login", expect=(401,), json={"host": HOST, "user": USER, "password": "wrong-password-x"})
    me = check(c, "sign in", "POST", "/api/session/login", json={"host": HOST, "user": USER, "password": PASS})
    if not me:
        for r in results:
            print(r)
        sys.exit("Sign-in failed, cannot continue")

    check(c, "session (signed in)", "GET", "/api/session")
    summary = check(c, "dashboard summary", "GET", "/api/dashboard/summary")
    subs = check(c, "subsystems", "GET", "/api/dashboard/subsystems")
    jq = check(c, "job queues", "GET", "/api/dashboard/job-queues")
    oq = check(c, "output queues", "GET", "/api/dashboard/output-queues")
    jobs = check(c, "jobs list", "GET", "/api/dashboard/jobs?limit=1000&sort=cpu_time")
    check(c, "jobs list filtered", "GET", "/api/dashboard/jobs?status=RUN&job_type=PJ&limit=50")
    check(c, "schedule (WRKJOBSCDE)", "GET", "/api/schedule")
    check(c, "events 1h", "GET", "/api/events?hours=1&limit=200")
    check(c, "operator messages", "GET", "/api/events/operator")
    check(c, "memory pools", "GET", "/api/system/pools")
    check(c, "disk units", "GET", "/api/system/disks")
    check(c, "system values", "GET", "/api/system/values?q=QSEC")
    check(c, "findings", "GET", "/api/findings")

    rows = (jobs or {}).get("rows", [])
    mine = next((r["job_name"] for r in rows if str(r.get("authorization_name", "")).upper() == USER.upper()), None) or (rows[0]["job_name"] if rows else None)
    if mine:
        for ep in ("info", "log", "locks", "open-files", "stack"):
            check(c, f"job {ep} (own job)", "GET", f"/api/jobs/{ep}?job={mine}")
    other = next((r["job_name"] for r in rows if str(r.get("authorization_name", "")).upper() != USER.upper()), None)
    if other:
        check(c, "job info (someone else's)", "GET", f"/api/jobs/info?job={other}")
        check(c, "job log (someone else's) refused or ok", "GET", f"/api/jobs/log?job={other}", expect=(200, 403))

    sb = next(iter((subs or {}).get("rows", [])), None)
    if sb:
        check(c, "subsystem detail", "GET", f"/api/dashboard/subsystems/detail?name={sb['subsystem_description']}&library={sb['subsystem_description_library']}")
    q = next(iter((jq or {}).get("rows", [])), None)
    if q:
        check(c, "job queue detail", "GET", f"/api/dashboard/job-queues/detail?name={q['job_queue_name']}&library={q['job_queue_library']}")
    o = next(iter((oq or {}).get("rows", [])), None)
    if o:
        check(c, "output queue detail", "GET", f"/api/dashboard/output-queues/detail?name={o['output_queue_name']}&library={o['output_queue_library_name']}")

    # impact analysis
    check(c, "impact status", "GET", "/api/impact/status")
    check(c, "impact sources (find program-reference tables)", "GET", "/api/impact/sources")
    check(c, "impact file search", "GET", "/api/impact/files?name=SYSTAB*&library=QSYS2")
    check(c, "impact file detail", "GET", "/api/impact/files/detail?library=QSYS2&name=SYSTABLES")
    check(c, "impact field search", "GET", "/api/impact/fields?name=TABLE_NAME&library=QSYS2&include_programs=true")
    check(c, "impact object where-used", "GET", "/api/impact/objects/where-used?name=QZDASOINIT&type=*PGM")
    check(c, "impact service-program binding", "GET", "/api/impact/objects/where-used?name=QSQSRVR&type=*SRVPGM")
    check(c, "impact program references", "GET", "/api/impact/programs/references?name=QZDASOINIT")

    # deep analysis modules (the list comes from the API itself)
    idx = check(c, "analysis index", "GET", "/api/analysis")
    for mod in [m["module"] for m in (idx or {}).get("modules", [])]:
        d = check(c, f"analysis {mod}", "GET", f"/api/analysis/{mod}")
        if d:
            kinds = {}
            for ck in d["checks"]:
                kinds[ck["status"]] = kinds.get(ck["status"], 0) + 1
            results[-1] = (results[-1][0], results[-1][1], results[-1][2],
                           f"kpis={len(d['kpis'])} checks={kinds} tables={[(t['key'], len(t['rows'])) for t in d['tables']][:6]} warnings={d['warnings'][:2]}")
    check(c, "analysis storage (library filter)", "GET", f"/api/analysis/storage?library={USER.upper()}*")
    check(c, "analysis database (library filter)", "GET", f"/api/analysis/database?library={USER.upper()}*")

    if WITH_AI:
        for scope in ({"type": "system"}, {"type": "job", "job": mine} if mine else None):
            if scope:
                t = time.time()
                with c.stream("POST", "/api/ai/analyze", json={"scope": scope}) as resp:
                    body = "".join(resp.iter_text()) if resp.status_code == 200 else resp.read().decode()[:90]
                ok = resp.status_code == 200 and len(body) > 200
                results.append(("PASS" if ok else "FAIL", f"AI {scope['type']}", time.time() - t, f"{resp.status_code} {resp.headers.get('x-ai-model','')} {len(body)} chars"))

    check(c, "sign out", "POST", "/api/session/logout")
    check(c, "data refused after sign-out", "GET", "/api/dashboard/summary", expect=(401,))

width = max(len(r[1]) for r in results)
fails = 0
for status, label, dt, note in results:
    fails += status == "FAIL"
    print(f"{'✓' if status == 'PASS' else '✗'} {label.ljust(width)}  {dt:6.1f}s  {note}")
print(f"\n{len(results) - fails}/{len(results)} passed")
sys.exit(1 if fails else 0)
