---
id: triage
agent: orchestrator
inputs:
  - .ccpr-docs/project/qa.md
outputs:
  - .ccpr-docs/project/qa.md
---
Turn the findings into bugs and decide with the human which ones block the
release. Performed by the orchestrator directly; subagents cannot talk to
the human and must not create or change work items.

1. Re-entrant: `ccpr runs --json` gives the epic id (the run's bound work
   item) and `ccpr item list --json --epic <epic-id>` lists what exists.
   For each finding of `## Findings` that has no bug yet (compare titles),
   create one with
   `ccpr item add --type bug --title "<title>" --priority <priority> --parent <epic-id> --body-file <file>`,
   where the scratch file holds the finding's expectation, actual result
   and reproduction.
2. Propose per bug whether it is release-blocking, with the reason (data
   loss, a broken must-have feature, a security control that does not work
   are blocking; cosmetic or rare cases usually are not). Show the human
   the list and confirm each one; the human's word decides.
3. A blocking bug stays under the epic. A non-blocking bug is taken out of
   the epic into the backlog: name the epic in its body with
   `ccpr item set <id> --clear-parent --body-file <file>`, where the file
   holds the original description and the line "Found in QA of epic
   <epic-id>, not release-blocking." Also decide with the human about any
   other item still open under the epic (see the manifest): finish it in
   `fix` or move it out the same way.
4. Before you write the section, replace each secret value and each piece of personal data in it, the human's words and the pasted output included, by its role (for example 'the API token', 'the reporter'); this is the only change to the pasted output.
   Append `## QA Decision` to `.ccpr-docs/project/qa.md`: per finding its bug id
   and whether it is blocking, with the reason and the human's changes in
   their words, and the verbatim output of
   `ccpr item list --epic <epic-id>` in a fenced block. Moved items no
   longer carry the epic, so list them by id. Keep `## Open Questions`
   (add it with "none" if empty).
