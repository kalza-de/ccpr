---
id: planning-later
version: 1
title: Planning with a later epic
summary: Fixture recipe whose epic is bound after the start (triage -> fix), for the engine CLI test suite.
work_item:
  mode: later
  types: [epic]
phases:
  - use: triage
    outcomes:
      bug: continue
      not_reproducible: "end:rejected"
  - use: fix
---
# Planning recipe

Fixture recipe used by the engine CLI test suite: a run starts without a work
item and gets its epic bound with `ccpr runs bind`.
