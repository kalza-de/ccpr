---
id: security-check
agent: security-master
outputs:
  - .ccpr-docs/releases/{run}-prepare.md
constraints:
  - "You have no shell: judge from the checklist, the release notes and the repository files you can read."
  - "Add only the `## Security Check` section to .ccpr-docs/releases/<run>-prepare.md; keep the other sections untouched."
  - "Never write a secret value, token, or internal host name, address or URL into the document: name them by role (for example 'the production host'), not by what they are."
  - "Do not invent findings: what you could not check is listed as `Not checked:` with the reason."
---
Add `## Security Check` as the last section of `.ccpr-docs/releases/<run>-prepare.md`.
The orchestrator puts the run id and the document path into your briefing; you
have no shell to look them up.

1. Read the checklist and the release notes.
2. Check what this release changes against security: new or changed
   dependencies, secrets and configuration, authentication and access,
   exposed ports and endpoints, and the data changes of the checklist.
3. Write the section: what you checked, what you found (with the file or
   checklist line), and whether the release may go ahead. A finding that
   blocks the release says so in words.
