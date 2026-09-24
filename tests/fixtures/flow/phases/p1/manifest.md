---
id: p1
title: Architecture
tags:
  - architecture
team:
  - dev
  - reviewer
inputs: []
outputs: []
steps:
  - spec
  - parallel:
      - build-a
      - build-b
exit:
  - type: manual
    check: "the architecture is ready"
---
# P1 phase

Fixture phase used by the flow engine test suite -- one sequential step
followed by a parallel group, mirroring the resolver's own "happy" fixture.
