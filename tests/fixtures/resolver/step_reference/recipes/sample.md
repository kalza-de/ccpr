---
id: sample
version: 1
title: Sample
summary: A recipe whose phase reuses a step of another phase.
work_item:
  mode: none
phases:
  - use: build
  - use: audit
---
# Sample recipe

Fixture recipe used by the step-reference tests.
