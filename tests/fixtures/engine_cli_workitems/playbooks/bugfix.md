---
id: bugfix
version: 1
title: Bugfix
summary: Fixture bugfix-like playbook for the work-item integration CLI tests (triage -> fix -> review -> postmortem); same shape as tests/fixtures/engine_cli's own bugfix.md, except work_item.mode is "optional" instead of "none" so a run here may carry a --work-item.
work_item:
  mode: optional
phases:
  - use: triage
    outcomes:
      bug: continue
      not_reproducible: "end:rejected"
  - use: fix
  - use: review
  - use: postmortem
dod:
  - type: command
    run: tests
---
# Bugfix playbook

Fixture playbook used by the engine CLI test suite.
