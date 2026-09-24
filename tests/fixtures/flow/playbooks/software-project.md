---
id: software-project
version: 1
title: Software Project
summary: Fixture playbook shaped like the real v1 software-project playbook, compressed to four phases, for the flow engine test suite.
work_item:
  mode: none
phases:
  - use: p0
  - use: p1
  - use: sprint
    repeat: per-sprint
  - use: p-final
dod:
  - type: manual
    check: "the release shipped"
---
# Software project playbook

Fixture playbook used by the flow engine test suite -- p0..p7 compressed to
four phases, but keeping a parallel group (p1) and a repeating phase
(sprint) so the flow engine's group and repeat handling are both exercised.
