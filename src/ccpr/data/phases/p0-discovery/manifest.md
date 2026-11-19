---
id: p0-discovery
title: Discovery
tags:
  - discovery
team:
  - konzeptor
  - system-architekt
inputs: []
outputs:
  - .ccpr-docs/project/discovery.md
steps:
  - inventory
  - analyse-code
  - interview
  - frame
  - decide
exit:
  - type: artifact
    path: .ccpr-docs/project/discovery.md
    sections:
      - Starting Point
      - Problem
      - Target Audience
      - Goals
      - Alternatives
      - Open Questions
      - Decision
  - type: review
    by: business-analyst
    check: >-
      the problem is specific (who has it, what exactly, with what
      consequence), the goals are checkable rather than vague wishes, the
      alternatives were really considered (including "do nothing" or an
      existing product) rather than listed for show, and the `## Decision`
      section (go or no_go plus the human's reason) is consistent with the
      rest of the document -- not a rubber stamp of whatever `konzeptor`
      wrote
  - type: manual
    check: "The human confirmed the problem, the goals and the target audience as written in .ccpr-docs/project/discovery.md"
---
# Discovery phase

P0 of a software project: "is this worth doing?" It produces one
document, `.ccpr-docs/project/discovery.md` -- one per project, not per run. A
later follow-up run overwrites it; git keeps the history.

## Three starting situations, one artifact

The step format has no conditions, so every step handles all three
situations itself and the output looks the same in each case:

- **Greenfield** -- an empty repo. `analyse-code` records
  "greenfield -- no existing code" in one line and moves on.
- **Existing code** -- `analyse-code` describes it read-only (purpose,
  stack, structure, state, obvious gaps).
- **Existing work items** -- `inventory` lists them and `interview`
  confirms with the human what still holds.
- **Existing documents** -- `inventory` lists discovery or concept
  documents it finds under `docs/` and the repo root; `interview` confirms
  their content with the human and asks only for the gaps. An old verdict
  in such a document is shown at `decide`, never adopted.

## Who talks to the human

Subagents cannot talk to the human, so the orchestrator interviews
(`inventory`, `interview` and `decide` are orchestrator steps); `konzeptor` only
structures what was gathered and flags gaps as Open Questions instead of
inventing answers.

## Go / no-go is the human's call

The phase's essence is the decision whether to continue. The recipe
declares two outcomes on this phase: `go` continues, `no_go` ends the run
as rejected. The last step, `decide`, has the orchestrator show the
finished document, ask the human, append a `## Decision` section (the
choice plus the reason in the human's words), marks itself done and only
then records the outcome with `ccpr outcome go|no_go` (the engine requires
the step done first; the outcome can be changed until the gate passes). The orchestrator never decides itself; an open
question that blocks the decision is a reason to ask, not to pick `go`
quietly.

A `no_go` document must still be complete: the gate runs before the run
ends as rejected. The human is asked for the decision first; confirming the
document (the `manual` criterion) comes at the gate right after.

## Judge: why `business-analyst`, and no `gate_by`

`konzeptor` writes the document, so it cannot grade it. The `review`
criterion names `business-analyst` directly: it is deliberately outside
the team and looks at the material with an economic eye -- is the problem
worth solving, do the goals hold up, were real alternatives weighed -- and
checks that the `## Decision` section is consistent with the rest. The hook
that limits which subagents may start admits it through that criterion, so
no `gate_by` is needed. `gate_by` is left unset on purpose: it would only
label the `manual` criterion with an agent judge, and that one is the
human's. Subagents do not run `ccpr gate` at all (a request); when the main session
judges a `manual` criterion with `ccpr gate-manual`, it gets a permission prompt.

## Regulatory content

Nothing regulatory is written here. Project-level regulatory packs attach
to this phase through its `discovery` tag.
