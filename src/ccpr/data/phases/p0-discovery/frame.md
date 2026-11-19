---
id: frame
agent: konzeptor
inputs:
  - .ccpr-docs/project/discovery.md
outputs:
  - .ccpr-docs/project/discovery.md
constraints:
  - "Never invent an answer. Whatever the interview did not establish goes under Open Questions, phrased as a question."
  - "Keep the Starting Point section as `inventory` and `analyse-code` left it, corrected only where the interview corrected it."
---
Turn the gathered material in `.ccpr-docs/project/discovery.md` into the
structured document. Replace the raw `## Interview` notes with these
sections, next to the existing `## Starting Point`:

- `## Problem` -- one precise statement: who has what problem with what
  consequence, plus the underlying causes as far as known.
- `## Target Audience` -- who suffers most (2-3 segments at most) and who
  is explicitly not meant.
- `## Goals` -- what success looks like, checkable where possible, plus
  the stated constraints.
- `## Alternatives` -- what exists or is used today, including doing
  nothing, and why each is not enough (or is).
- `## Open Questions` -- everything still unknown that matters for the
  go / no-go decision or for the next phase; write "none" only if that is
  really true.
