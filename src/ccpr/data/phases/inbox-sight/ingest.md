---
id: ingest
agent: orchestrator
---
Bring the filed findings into the inbox and list what is open. Performed
by the orchestrator directly.

1. Run `ccpr inbox ingest`: it turns the files agents dropped in
   `incoming/` into entries. Exit 1 with a list of files means it rejected
   them: fix each one per the reason it printed and file it again as a new
   file in `incoming/`, then run it again. Exit 1 with an error naming an
   inbox path (`cannot read <path> -- repair it; nothing was ingested`)
   means nothing was ingested: repair that path with the human, then run it
   again. A file that `ingest` skips (a directory, a symlink, a FIFO or a file
   without read permission) stays in `incoming/`: running it again does not
   help, so repair or remove that file by hand with the human.
2. Run `ccpr inbox --json` and keep the open entries (`fingerprint` is the
   entry id, with `kind`, `severity`, `location`, `summary`).
   If `counts.stuck` is present, a file in `incoming/` cannot be ingested: repair or remove it by
   hand with the human first, because the gate fails on it too.
   If `counts.unreadable` is present, repair that path with the human first:
   the counts may be too low. If `counts.invalid` is present, a file in
   `entries/` is not a valid entry and the counts may be too low as well: run
   `ccpr check .ccpr-state/inbox/entries` for the reason, then repair or
   delete that file with the human first. Only then, if nothing is open, there is
   nothing to triage: say so; only the human's manual confirmation then
   remains at the gate.
