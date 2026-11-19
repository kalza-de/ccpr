---
id: p3-security
title: Security
tags:
  - design
  - security
team:
  - security-master
inputs:
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/ux.md
outputs:
  - .ccpr-docs/project/security.md
steps:
  - threats
  - controls
exit:
  - type: artifact
    path: .ccpr-docs/project/security.md
    sections:
      - Assets
      - Threat Model
      - Authentication
      - Authorization
      - Data Protection
      - API Security
      - Threat Coverage
      - Accepted Risks
      - Open Questions
  - type: review
    by: system-architekt
    check: >-
      every threat id from the Threat Model appears in `## Threat Coverage`,
      every high or critical threat there has a control or an accepted risk
      with a reason, the controls fit the architecture in .ccpr-docs/project/architecture.md
      and are implementable with the chosen stack, and the threat model
      covers the components and interfaces of the architecture and the flows
      of .ccpr-docs/project/ux.md (if it has a UI)
  - type: manual
    check: "The human confirmed the accepted risks as written in .ccpr-docs/project/security.md"
---
# Security phase

P3 of a software project, part three: "what can go wrong, and what do we do
about it?" It produces one document, `.ccpr-docs/project/security.md` -- one per
project, not per run. A follow-up run overwrites it; git keeps the history.
It comes last in P3 so that it covers the UI flows too.

Regulatory content (GDPR etc.) is not written here; project-level
regulatory packs attach via tags.

## Input

`concept.md`, `architecture.md` and `ux.md` (which may be "not applicable"
for a project without a UI).

## Who does what

- `threats` (`security-master`) lists the assets and trust boundaries and
  builds the threat model, each threat with a severity.
- `controls` (`security-master`) covers authentication, authorization, data
  protection and API security, and maps each threat to a control or to an
  explicitly accepted risk in a compact `## Threat Coverage` table.

Both steps write into the same document; each adds only its own sections.

## Judge: why `system-architekt`, and no `gate_by`

`system-architekt` wrote the architecture and can tell whether the controls
fit it and are implementable. It is outside this team. The reviewer has no
shell, so everything it must check is written into the document. No
phase-level `gate_by`: it would only label the `manual` criterion with an
agent judge, and that one belongs to the human.
