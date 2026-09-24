---
id: build
title: Build
tags:
  - build
team:
  - dev
gate_by: qa
inputs: []
outputs: []
steps:
  - implement
  - parallel:
      - review-a
      - review-b
exit:
  - type: manual
    check: "build phase is done"
---
# Build phase

Fixture phase used by the resolver test suite.
