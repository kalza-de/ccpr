---
id: bugfix
version: 1
title: Bugfix
summary: Fixture playbook shaped like the real v1 bugfix playbook, for the flow engine test suite.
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
# Bugfix playbook

Fixture playbook used by the flow engine test suite.
