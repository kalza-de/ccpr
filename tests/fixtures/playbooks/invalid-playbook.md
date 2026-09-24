---
id: Not_Kebab_Case
version: 1
title: Broken Playbook
work_item:
  mode: required
phases:
  - use: p5-implementation
unexpected_field: true
---
# Broken playbook

Missing `summary`, an invalid `id`, and an unknown top-level field --
used as a regression fixture for `ccpr check`.
