/* ------------------------------------------------------------------ */
/* PGMREFCOL: system-wide program reference collection (Hawkeye-style) */
/*                                                                    */
/* Scans every user library and writes one row per program/object     */
/* reference into IMPACTLIB/PGMREF, which the web app reads.          */
/*                                                                    */
/* Create:  CRTCLPGM PGM(IMPACTLIB/PGMREFCOL) SRCFILE(IMPACTLIB/QCLSRC) */
/* Schedule nightly, for example:                                     */
/*   ADDJOBSCDE JOB(PGMREFCOL) CMD(CALL PGM(IMPACTLIB/PGMREFCOL))     */
/*              FRQ(*WEEKLY) SCDDAY(*ALL) SCDTIME(010000)              */
/*                                                                    */
/* The job must run under a profile that can see the libraries you    */
/* want covered. DSPPGMREF only reports objects the profile may read. */
/* ------------------------------------------------------------------ */
PGM
  DCL VAR(&LIB) TYPE(*CHAR) LEN(10) VALUE('IMPACTLIB')

  /* Build into a work file, then swap, so the app never reads a half-built table */
  DLTF FILE(&LIB/PGMREFNEW)
  MONMSG MSGID(CPF2105)

  DSPPGMREF PGM(*ALLUSR/*ALL) OBJTYPE(*ALL) OUTPUT(*OUTFILE) +
            OUTFILE(&LIB/PGMREFNEW) OUTMBR(*FIRST *REPLACE)
  /* CPF3CF2/CPF9899 style errors for unreadable libraries are skipped */
  MONMSG MSGID(CPF0000)

  DLTF FILE(&LIB/PGMREF)
  MONMSG MSGID(CPF2105)
  RNMOBJ OBJ(&LIB/PGMREFNEW) OBJTYPE(*FILE) NEWOBJ(PGMREF)
ENDPGM
