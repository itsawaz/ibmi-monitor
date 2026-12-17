# IBM i side setup

## 1. Read-only profile

```
CRTUSRPRF USRPRF(APPRO) PASSWORD(*NONE) INLMNU(*SIGNOFF) LMTCPB(*YES) +
          TEXT('Read-only profile for monitor web app')
CHGUSRPRF USRPRF(APPRO) PASSWORD(<strong password>)
```

- Grant `*USE` (and nothing more) to each application library you want visible:
  `GRTOBJAUT OBJ(MYLIB) OBJTYPE(*LIB) USER(APPRO) AUT(*USE)` and
  `GRTOBJAUT OBJ(MYLIB/*ALL) OBJTYPE(*ALL) USER(APPRO) AUT(*USE)`.
- The Db2 catalog only lists objects the profile is authorized to. Missing library authority means missing results.
- Active job and system status services need no special authority for basic columns. Some job detail
  may require `*JOBCTL` special authority. Grant it only if you need it, since it also allows job control
  through other interfaces. The web app never issues job commands.

## 2. Program reference collection (feeds "where used")

IBM i has no SQL view for DSPPGMREF data, so a scheduled job writes it to a table the app reads.

### System-wide scan (recommended, Hawkeye-style)

`PGMREFCOL.clp` in this folder scans every user library in one pass with `DSPPGMREF PGM(*ALLUSR/*ALL)`,
builds into a work file and then swaps it in, so the app never reads a half-built table.
Compile it, schedule it nightly, and the app answers where-used questions across all libraries.
I haven't been able to run this on a real system, so check the first run's job log.

- Run it under a profile that can see all libraries you care about. `DSPPGMREF` only reports objects the profile is authorized to.
  The web app's read-only profile then needs `*USE` on `IMPACTLIB` and the `PGMREF` file only.
- A full scan of a large system can take a long time and many resources. Schedule it off-hours.
- Where the table lives (`IMPACTLIB`) has no effect on coverage. Only the libraries scanned do.

### On PUB400 (testing)

PUB400 is a shared public server, so don't scan `*ALLUSR` there: it covers other users' libraries and puts heavy load on a free system.
Scan your own library plus a few others you are allowed to read, using the per-library form below.
Catalog-based analysis (fields, logicals, views, indexes, triggers, FKs) already works system-wide without any scan.

### Per-library form

```
CRTLIB IMPACTLIB
/* First library replaces the file, the others append */
DSPPGMREF PGM(MYLIB1/*ALL) OBJTYPE(*ALL) OUTPUT(*OUTFILE) +
          OUTFILE(IMPACTLIB/PGMREF) OUTMBR(*FIRST *REPLACE)
DSPPGMREF PGM(MYLIB2/*ALL) OBJTYPE(*ALL) OUTPUT(*OUTFILE) +
          OUTFILE(IMPACTLIB/PGMREF) OUTMBR(*FIRST *ADD)
GRTOBJAUT OBJ(IMPACTLIB) OBJTYPE(*LIB) USER(APPRO) AUT(*USE)
GRTOBJAUT OBJ(IMPACTLIB/PGMREF) OBJTYPE(*FILE) USER(APPRO) AUT(*USE)
```

Put the `DSPPGMREF` lines in a CL program and schedule it nightly with `ADDJOBSCDE`.
Run one `DSPPGMREF` per library (add a line per library). The first replaces and the rest add.
On PUB400, use your own library (for example `<yourid>1`) in place of `MYLIB1`/`IMPACTLIB`, and set `PGMREF_TABLE` to match.
Also consider `OBJTYPE(*ALL)` for modules and service programs. Query objects (`*QRYDFN`) can be added the same way.

Optional index to speed up lookups:

```sql
CREATE INDEX IMPACTLIB.PGMREF_I1 ON IMPACTLIB.PGMREF (WHFNAM, WHLNAM);
CREATE INDEX IMPACTLIB.PGMREF_I2 ON IMPACTLIB.PGMREF (WHPNAM, WHLIB);
```

## 3. Connection method

**Mapepire** (`DB_BACKEND=mapepire`): needs the Mapepire server component running on the IBM i (default port 8076).
PUB400 already runs it. See https://mapepire-ibmi.github.io for installation on your own system.

**ODBC** (`DB_BACKEND=odbc`): install the IBM i Access Client Solutions ODBC driver (Linux/macOS/Windows package) on the machine that runs the backend.
Check the driver name with `odbcinst -q -d` and set `ODBC_DRIVER` in `backend/.env` to match.
