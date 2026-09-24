---
id: bugfix
version: 1
title: Bugfix
summary: Fix a reported bug end to end, from repro to regression test.
work_item:
  mode: required
  types:
    - bug
phases:
  - use: p5-implementation
  - use: p6-quality
    team: []
    outcomes:
      pass: continue
      fail: "end:regression"
dod:
  - type: command
    run: tests
---
# Bugfix playbook

Fixes a single reported bug: reproduce, fix, add a regression test,
close.
