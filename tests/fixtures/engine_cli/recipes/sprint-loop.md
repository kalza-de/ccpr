---
id: sprint-loop
version: 1
title: Sprint loop
summary: Fixture recipe with one phase repeated per sprint, for the engine CLI test suite.
work_item:
  mode: none
phases:
  - use: fix
    repeat: per-sprint
---
# Sprint loop recipe

Fixture recipe used by the engine CLI test suite: a single phase that repeats
once per sprint, so `ccpr sprint start` has a phase it may run in.
