---
id: unattended-loop
version: 1
title: Unattended loop
summary: Fixture recipe whose only phase has an unattended step, for the sprint runner tests.
work_item:
  mode: none
phases:
  - use: sprint-build
    repeat: per-sprint
---
# Unattended loop recipe

Fixture recipe for the sprint runner tests.
