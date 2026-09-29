---
id: sample
version: 1
title: Sample
summary: A minimal recipe exercising the mcp_tools resolver field (IC-46).
work_item:
  mode: none
phases:
  - use: declared
  - use: unset
  - use: overridden
    mcp_tools:
      - "mcp__slack__*"
---
# Sample recipe

Fixture recipe used by the resolver's mcp_tools test suite.
