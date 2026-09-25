---
id: bugfix
version: 1
title: Bugfix
summary: Fixture bugfix-like playbook for the engine CLI test suite (triage -> fix -> review -> postmortem).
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
