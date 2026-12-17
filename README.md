# IBM i Monitor & Impact Analysis

Read-only web app for IBM i (AS/400).

- **System dashboard** with drill-down on every row. Click anything to open a detail drawer (the URL holds the view, so links can be shared):
  - Overview: CPU, ASP, job counts, a subsystem radar, and **Needs attention**, which lists jobs in MSGW/LCKW, long batch runs, held queues, severe history-log messages and storage pressure.
  - Jobs (WRKACTJOB with filters, sorting, CSV export) and, per job: all attributes, running SQL, **job log** (filter by severity and text, expandable second-level text and call origin), history log, locks, open files and call stack.
  - Subsystems (jobs and storage pools), job queues, output queues (spooled files), **job schedule entries (WRKJOBSCDE)**, events (history log and QSYSOPR), and system (memory pools, disk units, system values).
- **Impact analysis** (Hawkeye-style): file, field, object and program where-used.

Backend: Python, FastAPI, pyodbc. Frontend: React, TypeScript, Vite.

## Run it with sample data (no IBM i)

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # MOCK_MODE=true by default
.venv/bin/uvicorn app.main:app --reload --port 8000

cd ../frontend
npm install && npm run dev      # http://localhost:5173
```

## Connect to a real IBM i

1. Follow `ibmi/setup.md` (read-only profile, DSPPGMREF collection job, connection method).
2. In `backend/.env` set `MOCK_MODE=false`, `DB_BACKEND`, `IBMI_HOST`, `IBMI_USER`, `IBMI_PASSWORD`, `PGMREF_TABLE`.

`DB_BACKEND=mapepire` uses the Mapepire websocket server (no driver install, needs the Mapepire
server component on the IBM i). `DB_BACKEND=odbc` uses pyodbc with the IBM i Access ODBC driver.
Both run the same queries through the same read-only guard.

### Testing on PUB400

PUB400 runs Mapepire on port 8076 with a self-signed certificate. Use `DB_BACKEND=mapepire`,
`IBMI_HOST=pub400.com`, `MAPEPIRE_IGNORE_UNAUTHORIZED=true`, your own user and password, and
`PGMREF_TABLE=<yourid>1.PGMREF`. Edit `.env` yourself so the password stays out of chat and git.
The dashboard shows the whole shared system, and impact analysis only sees objects your profile can access.

## How read-only is enforced

1. The IBM i profile has only `*USE` authority. This is the real control.
2. The connection opens read-only (ODBC access mode, or the `access=read only` JDBC property for Mapepire).
3. Every statement must be a single `SELECT`/`WITH`, and write keywords are rejected before execution (`app/db.py`).
4. The API accepts only `GET`. All user input goes through bound parameters.

## Where the impact data comes from

| Feature | Source |
|---|---|
| File details, fields | `QSYS2.SYSTABLES`, `SYSCOLUMNS` |
| Logicals/views, indexes, triggers, FKs, SQL routines | `SYSVIEWDEP`, `SYSINDEXES`, `SYSTRIGGERS`, `SYSREFCST`/`SYSCST`, `SYSROUTINEDEP` |
| Programs using a file/object, program references | DSPPGMREF output file (`PGMREF_TABLE`) |
| Programs bound to a service program | `QSYS2.BOUND_SRVPGM_INFO` |
| Dashboard | `SYSTEM_STATUS_INFO`, `ACTIVE_JOB_INFO`, `SUBSYSTEM_INFO`, `JOB_QUEUE_INFO`, `ASP_INFO` |

Limits:

- Program references are only as fresh as the last DSPPGMREF run. The page shows the refresh stamp.
- DSPPGMREF records files, not individual fields. Field where-used lists files containing the field, plus the programs using those files.
- Source-level analysis (field used inside RPG/CL source, copybooks, dynamic calls) needs source scanning, which is not included.
- Requires IBM i 7.3 or later for most services.

## Speed

- The backend keeps a pool of connections (`MAPEPIRE_POOL_SIZE`), so a slow query such as the history log no longer blocks the rest.
- Results are cached. A result that just expired is still shown at once while a fresh copy loads in the background (`STALE_SECONDS`).
- While someone uses the app, a background task keeps the common screens warm every `WARM_INTERVAL_SECONDS`. It stops after 5 minutes without requests, so an idle app does not poll the IBM i.
- The browser keeps what it has loaded, fetches the other tabs shortly after start-up, and prefetches a job when you hover over it.

## Authority for the drill-down views

| View | Needs |
|---|---|
| Active jobs, job attributes, subsystems, queues, schedule, system | Basic read authority. Works for any profile. |
| Job log, open files of **other users' jobs** | `*JOBCTL` special authority on the app's profile. Without it the app shows an authorization message. |
| QSYSOPR messages | `*USE` to the message queue |
| History log | `*USE` to the QHST log files, and large systems can take 10 to 30 s to scan. Defaults look back 1 hour. |

`*JOBCTL` also allows job control through other interfaces. The app never issues job commands, but grant it only
if you want job logs of other users' jobs.

## Not included yet

- User login/authorization for the web app. Run it on a trusted network or behind your reverse proxy/SSO until that is added. The API exposes system data to anyone who can reach it.
- Automated tests.
