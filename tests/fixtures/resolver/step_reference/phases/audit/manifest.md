---
id: audit
title: Audit
tags:
  - review
team:
  - reviewer
gate_by: qa
inputs: []
outputs: []
steps:
  - check
  - second
exit:
  - type: manual
    check: "audit phase is done"
---
# Audit phase

Owns the steps that the build phase reuses.
