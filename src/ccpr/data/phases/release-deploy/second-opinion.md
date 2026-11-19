---
id: second-opinion
agent: qa-tester
inputs:
  - .ccpr-docs/releases/{run}-prepare.md
  - .ccpr-docs/releases/{run}-deploy.md
outputs:
  - .ccpr-docs/releases/{run}-deploy.md
constraints:
  - "You have no shell: judge only from the log, you cannot repeat the deployment or the smoke tests."
  - "Add only the `## Second Opinion` section to .ccpr-docs/releases/<run>-deploy.md; keep the other sections untouched."
  - "Do not rerun, fix or edit the log's results: a doubt becomes a line in your section."
---
Read `.ccpr-docs/releases/<run>-deploy.md` against the rollback plan of
`.ccpr-docs/releases/<run>-prepare.md` and add `## Second Opinion` as the last section.
The orchestrator puts the run id and the document path into your briefing; you
have no shell to look them up.

Say whether the steps in the log lead to the stated version, whether each
smoke test covers a main path and its result is credible from what the log
shows, whether a red test or a rollback is explained, and whether the rollback
plan could be carried out as written. Name every gap as a line starting
`Doubt:` with the log line it concerns; with none, say so. A secret value,
token, or internal host name, address or URL that you see in the log is a gap
too: name its log line without repeating it.
