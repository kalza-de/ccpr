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
  - cleanup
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

Records how the release is watched, marks the milestone released and removes the files of closed runs.

## Who does what

- `monitoring` (`devops`) writes the monitoring notes and, where the project
  needs one, the runbook.
- `mark-released` (the orchestrator, in the main session, never a subagent)
  runs `ccpr milestone release <name>`. With a tracker whose `milestone_mode`
  is `human` the human marks the version released in the tracker instead.
- `cleanup` (the orchestrator, in the main session, never a subagent) runs
  `ccpr cleanup --remove` without asking and tells the human what it removed and
  what stays. It removes the files of closed runs and closed inbox entries in one
  commit of its own, after the tag and the milestone are final. The commit is
  local; ccpr never pushes it. This run's own files stay until the next cleanup.
  A failed cleanup is reported and does not block the gate: the release is
  already out.

## The gate

`exit[1]` is `workitems: milestone-released`: it passes when the run's
milestone is marked released and fails with `not released yet` otherwise.
