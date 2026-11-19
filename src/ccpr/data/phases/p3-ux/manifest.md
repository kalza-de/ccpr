---
id: p3-ux
title: UX
tags:
  - design
  - ux
team:
  - ux-designer
inputs:
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
outputs:
  - .ccpr-docs/project/ux.md
steps:
  - need
  - design
exit:
  - type: artifact
    path: .ccpr-docs/project/ux.md
    sections:
      - Decision
      - User Flows
      - Screens
      - Accessibility
      - Dark Mode
  - type: review
    by: konzeptor
    check: >-
      for a project with a UI: the user flows cover the MVP features and user
      journeys of .ccpr-docs/project/concept.md, every screen belongs to a flow, and
      accessibility and dark mode are addressed concretely; for a project
      without a UI (`## Decision` starts with `no-ui`): fail if
      .ccpr-docs/project/concept.md mentions screens, pages, forms, dashboards, an
      app or any interactive interface in its features or journeys;
      otherwise the reason must be plausible (e.g. a library, a service or a
      non-interactive CLI), and every other section says "not applicable"
  - type: manual
    check: "The human confirmed the UX (or the no-UI decision) as written in .ccpr-docs/project/ux.md"
---
# UX phase

P3 of a software project, part two: "how does it look and feel to use?"
It produces one document, `.ccpr-docs/project/ux.md` -- one per project, not per
run. A follow-up run overwrites it; git keeps the history.

## Optional by design, without a format change

Not every project has a user interface. The phase decides this itself: the
`need` step asks the human and writes `## Decision`, whose first word is
`ui` or `no-ui`, followed by the reason; `design` branches on that first word. No outcome is needed; both cases continue. A no-ui project
passes this phase in minutes by design: the `design` step writes "not
applicable -- no user interface (see Decision)" under each remaining
section and stops. The document keeps the same sections either way.

## Who does what

- `need` is an orchestrator step: only the orchestrator can talk to the
  human.
- `design` (`ux-designer`) writes, for a ui project, the user flows for the
  MVP journeys, screens as textual wireframes, navigation, accessibility
  and dark mode.

## Judge: why `konzeptor`, and no `gate_by`

`konzeptor` owns the features and journeys in `concept.md` and can check
that the UX covers them (or that no UI is plausible). It does not write
this document and is outside this team. No phase-level `gate_by`: it would
only label the `manual` criterion with an agent judge, and that one belongs
to the human.
