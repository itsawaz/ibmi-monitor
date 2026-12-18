# IBM i Monitor & Impact Analysis

Read-only web app for IBM i (AS/400).

- **System dashboard** with drill-down on every row. Click anything to open a detail drawer (the URL holds the view, so links can be shared):
  - Overview: CPU, ASP, job counts, a subsystem radar, and **Needs attention**, which lists jobs in MSGW/LCKW, long batch runs, held queues, severe history-log messages and storage pressure.
  - Jobs (WRKACTJOB with filters, sorting, CSV export) and, per job: all attributes, running SQL, **job log** (filter by severity and text, expandable second-level text and call origin), history log, locks, open files and call stack.
  - Subsystems (jobs and storage pools), job queues, output queues (spooled files), **job schedule entries (WRKJOBSCDE)**, events (history log and QSYSOPR), and system (memory pools, disk units, system values).
- **Impact analysis** (Hawkeye-style): file, field, object and program where-used.

**Live demo (sample data, no account needed): https://ibmi-monitor.vercel.app**
Sign in there with your own PUB400 profile to see real data, or use "Explore with sample data".

Backend: Python, FastAPI, Mapepire. Frontend: React, TypeScript, Vite.

## Run it with sample data (no IBM i)

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # MOCK_MODE=true by default
.venv/bin/uvicorn app.main:app --reload --port 8000

cd ../frontend
npm install && npm run dev      # http://localhost:5173
```

## Deep analysis

The **Deep analysis** page checks the whole system against fixed rules and shows the evidence. Each area has KPIs, checks
with a plain "what to do", detail tables you can click into, and its own AI explanation.

| Area | What it looks at |
|---|---|
| Workload | Jobs waiting on a message or lock, batch jobs running for hours, temp storage and disk I/O hogs, CPU by user, client addresses |
| Storage | ASP and disk units (imbalance, busy, SSD wear), memory pools, largest tables and deleted rows |
| Database | Index advice from the system's advisor, indexes no query uses, tables to reorganize, journals piling up receivers |
| Security | Security system values against hardening guidance, user profiles (`*ALLOBJ`, expired, failed sign-ons) when visible |
| Network | Listening services (unencrypted ones flagged), connections by state, remote address and port |
| Reliability | Schedule (held, failed, next 24 h), job queues without a subsystem, queue age, subsystem limits, spooled output |
| Messages | History log trends, noisiest error ids and senders (short window, because the log is slow to scan) |

**AI health report.** One click gathers every area and has Gemini write a report: executive summary, scorecard, ranked
actions with evidence, findings by area, what to watch, and what it could not assess because of missing authority.
Download it as Markdown or print it to PDF.

## Which programs use this file?

The IBM i has no SQL view of program references. The only source IBM documents is the `DSPPGMREF` command, which writes a
table. This app is read-only and cannot run commands, so it reads that table. Everything else in impact analysis
(fields, logicals, views, indexes, triggers, foreign keys, routines) works without it. On the Impact page the app lists
program reference tables you can read, and you choose one. Create one once with
`DSPPGMREF PGM(YOURLIB/*ALL) OBJTYPE(*ALL) OUTPUT(*OUTFILE) OUTFILE(YOURLIB/PGMREF) OUTMBR(*FIRST *REPLACE)`.

## Testing against a real system

`backend/scripts/live_check.py` signs in and calls every endpoint, including the AI ones with `--ai`:

```bash
cd backend
IBMI_CHECK_USER=MYUSER IBMI_CHECK_PASS='secret' python scripts/live_check.py --ai
```

Credentials come from the environment and are never stored. `scripts/probe.py` runs ad-hoc read-only queries.

## Sign in

The first screen asks for your own IBM i user name and password (and, optionally, a free Gemini API key). Nothing about
any user lives in `.env`. Credentials are checked against the IBM i before a session starts, then kept only in an
encrypted, http-only cookie (`APP_SECRET`), and each user gets their own connections and cache. "Explore with sample data"
needs no account. The server only signs in to hosts listed in `ALLOWED_HOSTS` (default `pub400.com`).

## AI analysis (Gemini, optional)

With a key, an **AI briefing** appears on the overview, and an **AI analysis** panel on every job, file, field, object and
program view. It sends a capped summary of the data on screen to Google Gemini and streams back a ranked analysis with
evidence and read-only next steps. It tries the free models in `GEMINI_MODELS` in order and falls back when one is out of quota.
It cannot query or change anything. On the free tier Google may use prompts to improve its products, so avoid it for confidential data.

## Connect to a real IBM i

1. Follow `ibmi/setup.md` (read-only profile, DSPPGMREF collection job, connection method).
2. Start the app and sign in with your own profile. Set `ALLOWED_HOSTS` if your system is not `pub400.com`.

The app connects through the Mapepire websocket server (no driver install, needs the Mapepire server component on the IBM i).
All queries go through the read-only guard.

### Testing on PUB400

PUB400 runs Mapepire on port 8076 with a self-signed certificate (`MAPEPIRE_IGNORE_UNAUTHORIZED=true`). Sign in with your
PUB400 profile. The program reference table defaults to `<USER>1.PGMREF`, which you can change under "advanced" on the sign-in screen.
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

## Deploy your own copy on Vercel

1. Fork this repo, then import it at vercel.com/new. `vercel.json` already routes `/api/*` to the serverless backend and serves the React app.
2. Set these environment variables: `APP_SECRET` (a long random string), `WARM_ENABLED=false`, and `GEMINI_ALLOW_SERVER_KEY=false`.
   Leave `GEMINI_API_KEY` empty on a public site, otherwise anyone could use your Gemini quota. Visitors paste their own key.
3. Every push to `main` deploys to production, and every pull request gets a preview.

People type their IBM i password into whatever site hosts this app, so only share a deployment you control with people you trust.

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
