---
id: release-prepare
title: Release preparation
tags:
  - release
team:
  - devops
  - tech-writer
  - security-master
inputs: []
outputs:
  - .ccpr-docs/releases/{run}-release-notes.md
  - .ccpr-docs/releases/{run}-prepare.md
steps:
  - notes
  - checklist
  - security-check
exit:
  - type: workitems
    check: milestone-done
  - type: artifact
    path: .ccpr-docs/releases/{run}-release-notes.md
    sections:
      - Changes
      - Upgrade Notes
      - Known Issues
  - type: artifact
    path: .ccpr-docs/releases/{run}-prepare.md
    sections:
      - Config and Secrets
      - Data Changes
      - Rollback Plan
      - Version Tag and CI
      - Security Check
  - type: review
    by: security-master
    check: >-
      judging by .ccpr-docs/releases/{run}-prepare.md, the release security check
      names what was checked and what it found, every checklist item is
      checked or marked not applicable with a reason, the rollback plan names
      concrete steps, and no secret value, token or internal host name, address or
      URL appears in the document
    fresh: true
---
# Release preparation phase

Gets one milestone ready to ship. It writes two documents and changes no
production code.

## Who does what

- `notes` (`tech-writer`, no shell) writes the release notes from the listing of the
  milestone's items that the orchestrator hands over (`ccpr item list --milestone <name>`).
- `checklist` (`devops`) writes the preparation checklist.
- `security-check` (`security-master`) adds the release security check as the
  last section of the checklist document.

## The first criterion

`exit[0]` is `workitems: milestone-done`: it fails while any item of the run's
milestone is open, in progress or resolved, and names those items. It is the
first criterion on purpose: nothing else is worth checking while work is open.

## Judge: `exit[3]` needs `fresh: true`

`security-master` wrote the security check, so it is on the team. A team
member may judge only as a new instance (`fresh: true`), reading the committed
document instead of trusting what it wrote earlier in the phase.

## What this phase does not assume

It reads the milestone's items and the project's repository, nothing about how
the earlier runs that built the items were organised.
