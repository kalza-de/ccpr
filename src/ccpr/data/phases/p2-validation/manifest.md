---
id: p2-validation
title: Validation
tags:
  - validation
team:
  - business-analyst
  - senior-developer
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
outputs:
  - .ccpr-docs/project/validation.md
steps:
  - assumptions
  - technical-check
  - evidence
  - verdict
exit:
  - type: artifact
    path: .ccpr-docs/project/validation.md
    sections:
      - Assumptions
      - Technical Checks
      - Evidence
      - Verdict
      - Decision
  - type: review
    by: konzeptor
    check: >-
      every high-risk assumption has a verdict that is backed by cited
      evidence (a source, a number, command output) or by an explicit
      accepted-risk reason in the human's words, opinions are labelled as
      opinions and not passed off as evidence, the technical checks show what
      was tried and what came out, and the `## Decision` section (proceed or
      stop plus the human's reason) is consistent with the verdicts -- in
      particular a `proceed` despite a refuted `core` assumption (one
      whose failure means the MVP does not work) must be flagged
  - type: manual
    check: "The human confirmed the verdicts and the decision as written in .ccpr-docs/project/validation.md"
---
# Validation phase

P2 of a software project: "do the assumptions the concept rests on hold?"
It produces one document, `.ccpr-docs/project/validation.md` -- one per project,
not per run. A follow-up run overwrites it; git keeps the history.

## Input

`.ccpr-docs/project/discovery.md` and `.ccpr-docs/project/concept.md` from the earlier
phases.

## Who does what

- `assumptions` (`business-analyst`) lists only the risky assumptions
  (user/market, technical, business), each with impact, uncertainty and a
  concrete way to test it, and names what it left out as low-risk.
- `technical-check` (`senior-developer`) tests the high-risk technical
  assumptions with a throwaway spike or a focused analysis. Spike code never
  stays in the repo; only findings go into the document.
- `evidence` and `verdict` are orchestrator steps: only the orchestrator
  can talk to the human and search the web. `evidence` collects sources for
  the user/market/business assumptions; a claim without a source is written
  down as an opinion. `verdict` rules on each assumption and asks the human
  to proceed or stop.

## Proceed or stop

The recipe declares two outcomes: `proceed` continues, `stop` ends the run
as rejected. A refuted core assumption means `stop`. There is no way back
to P1 inside the run: the concept is changed in a new run. The `verdict`
step writes the `## Decision` section, marks itself done and only then
records the outcome with `ccpr outcome proceed|stop` (the engine requires
the step done first; the outcome can be changed until the gate passes).

## Judge: why `konzeptor`, and no `gate_by`

`konzeptor` owns the concept and can tell whether the evidence really
supports it; it does not write this document, and it is outside this team.
No phase-level `gate_by`: it would only label the `manual` criterion with
an agent judge, and that one belongs to the human.
