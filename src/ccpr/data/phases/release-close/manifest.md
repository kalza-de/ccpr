---
id: release-close
title: Release close
tags:
  - release
team:
  - devops
inputs:
  - .ccpr-docs/releases/{run}-deploy.md
outputs:
  - .ccpr-docs/releases/{run}-close.md
steps:
  - monitoring
  - mark-released
exit:
  - type: artifact
    path: .ccpr-docs/releases/{run}-close.md
    sections:
      - Monitoring
      - Runbook
  - type: workitems
    check: milestone-released
---
# Release close phase

Records how the release is watched and marks the milestone released.

## Who does what

- `monitoring` (`devops`) writes the monitoring notes and, where the project
  needs one, the runbook.
- `mark-released` (the orchestrator, in the main session, never a subagent)
  runs `ccpr milestone release <name>`. With a tracker whose `milestone_mode`
  is `human` the human marks the version released in the tracker instead.

## The gate

`exit[1]` is `workitems: milestone-released`: it passes when the run's
milestone is marked released and fails with `not released yet` otherwise.
