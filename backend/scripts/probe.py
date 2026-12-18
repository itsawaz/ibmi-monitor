"""Run read-only probe queries against a real IBM i and show columns, row counts and errors.

    IBMI_CHECK_USER=... IBMI_CHECK_PASS=... python scripts/probe.py "SELECT ..." ["SELECT ..."]
Each statement still goes through the app's read-only guard.
"""
import os
import sys
import time
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import get_settings  # noqa: E402
from app.db import Db, QueryError  # noqa: E402

user, pw = os.environ["IBMI_CHECK_USER"], os.environ["IBMI_CHECK_PASS"]
s = get_settings().model_copy(update={"mock_mode": False, "db_backend": "mapepire", "ibmi_host": os.environ.get("IBMI_CHECK_HOST", "pub400.com"), "ibmi_user": user, "ibmi_password": pw})
db = Db(s)
for sql in sys.argv[1:]:
    t = time.time()
    try:
        rows = db.query("probe", sql, [], limit=int(os.environ.get("N", "5")), ttl=0)
        print(f"OK  {time.time()-t:5.1f}s  {len(rows)} rows  {sql[:110]}")
        if rows:
            print("    columns:", ", ".join(rows[0].keys())[:600])
            for r in rows[: int(os.environ.get("SHOW", "2"))]:
                print("    ", {k: (str(v)[:40] if v is not None else None) for k, v in list(r.items())[:14]})
    except QueryError as e:
        print(f"ERR {time.time()-t:5.1f}s  {sql[:100]}\n    {str(e)[:200]}")
