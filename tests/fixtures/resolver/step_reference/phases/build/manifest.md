---
id: build
title: Build
tags:
  - build
team:
  - dev
  - reviewer
gate_by: qa
inputs: []
outputs: []
steps:
  - implement
  - parallel:
      - audit/check
      - audit/second
exit:
  - type: manual
    check: "build phase is done"
---
# Build phase

Reuses two steps of the audit phase.
