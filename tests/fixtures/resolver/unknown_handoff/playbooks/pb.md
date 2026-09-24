---
id: pb
version: 1
title: PB
summary: Fixture playbook with an outcome handoff to a nonexistent playbook.
work_item:
  mode: none
phases:
  - use: p1
    outcomes:
      fail: "handoff:missing-playbook"
---
# PB
