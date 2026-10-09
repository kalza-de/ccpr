---
id: ingest
agent: orchestrator
---
Bring the filed findings into the inbox and list what is open. Performed
by the orchestrator directly.

1. Run `ccpr inbox ingest`: it turns the files agents dropped in
   `incoming/` into entries. Exit 1 means it rejected a file: fix each
   one per the reason it printed and file it again as a new file in
   `incoming/`, then run it again.
2. Run `ccpr inbox --json` and keep the open entries (`fingerprint` is the
   entry id, with `kind`, `severity`, `location`, `summary`). Nothing open
   means nothing to triage: say so; only the human's manual confirmation
   then remains at the gate.
