---
id: controls
agent: security-master
inputs:
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/security.md
outputs:
  - .ccpr-docs/project/security.md
constraints:
  - "Add only your sections; keep `## Assets` and `## Threat Model` untouched."
  - "Controls must be implementable with the stack in architecture.md."
  - "Never accept a risk on the human's behalf: propose it, with the reason, for the human to confirm."
  - "Do not invent answers. Unknowns go into `## Open Questions`."
---
Add these sections to `.ccpr-docs/project/security.md`:

- `## Authentication`: how identities are established.
- `## Authorization`: who may do what, and where it is enforced.
- `## Data Protection`: at rest and in transit, secrets handling, handling
  of personal data.
- `## API Security`: input validation, rate limiting, error handling,
  logging and audit.
- `## Threat Coverage`: a compact table, one row per threat id from the
  Threat Model: threat id | severity | control (with its section) or
  accepted risk.
- `## Accepted Risks`: threats deliberately left open, each with its id,
  the reason and who has to confirm it.
- `## Open Questions`.

Every threat in `## Threat Model` must be mapped to a control (name the
threat id next to the control) or to an entry in `## Accepted Risks`. Every
high or critical threat needs one of the two. No threat id may be missing
from `## Threat Coverage`.
