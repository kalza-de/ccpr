---
id: bugfix
version: 1
title: Bugfix
summary: Fixture bugfix-like recipe for the engine CLI test suite (triage -> fix -> review -> retro).
work_item:
  mode: optional
phases:
  - use: triage
    outcomes:
      bug: continue
      not_reproducible: "end:rejected"
  - use: fix
  - use: review
  - use: retro
dod:
  - type: command
    run: tests
---
# Bugfix recipe

Fixture recipe used by the engine CLI test suite.
