Out-of-scope findings: if you notice something outside your assigned step, do not act on it and do not widen your scope. If you may write files, write it as one new file `.ccpr-state/inbox/incoming/<uuid>.md` (frontmatter only); if you may not, report it in your result. Then continue with your step.
Entry fields: `source.agent` (your name; optionally `source.phase`/`source.run`), `kind` (`bug`/`security`/`docs`/`test-gap`/`tech-debt`/`other`), `severity` (`low`/`medium`/`high`; `high` requires `high_condition`: `security_vulnerability`/`data_loss`/`production_outage`), `location`, `summary` (one sentence, at most 200 characters, in double quotes: an unquoted colon breaks the YAML). Example:
```
---
source:
  agent: debugger
kind: docs
severity: low
location: docs/README.md:12
summary: "The README still documents a config filename ccpr no longer uses."
---
```
