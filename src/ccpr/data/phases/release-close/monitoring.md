---
id: monitoring
agent: devops
inputs:
  - .ccpr-docs/releases/{run}-deploy.md
outputs:
  - .ccpr-docs/releases/{run}-close.md
constraints:
  - "Write only what applies: a section the project does not need says `not applicable` with the reason."
  - "Never write a secret value, token, or internal host name, address or URL into the document: name them by role (for example 'the production host'), not by what they are."
  - "Do not run engine transitions, do not push and do not mark the milestone released: that is the next step, in the main session."
---
Write `.ccpr-docs/releases/<run>-close.md` (the run id is `ccpr status --json`'s `run`
field) from the deployment log.

```markdown
# Release close: <milestone>

## Monitoring
[What to watch after this release: the signals, where they are read, and what
level calls for action. Or `not applicable: <reason>`.]

## Runbook
[How to operate the new version: start, stop, the usual failures and the first
response to each. Or `not applicable: <reason>`.]
```
