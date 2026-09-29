---
id: pb
version: 1
title: PB
summary: Fixture recipe with an outcome handoff to a nonexistent recipe.
work_item:
  mode: none
phases:
  - use: p1
    outcomes:
      fail: "handoff:missing-recipe"
---
# PB
