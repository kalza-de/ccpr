---
id: bugfix
version: 1
title: Bugfix
summary: Fixture recipe shaped like the real v1 bugfix recipe, for the flow engine test suite.
work_item:
  mode: none
phases:
  - use: triage
    outcomes:
      bug: continue
      change_request: "end:change-request"
      not_reproducible: "end:rejected"
      needs_feature: "handoff:feature-request"
  - use: fix
  - use: review
  - use: postmortem
dod:
  - type: manual
    check: "the ticket is closed"
---
# Bugfix recipe

Fixture recipe used by the flow engine test suite.
