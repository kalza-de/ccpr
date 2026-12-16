---
id: inventory
agent: orchestrator
outputs:
  - .ccpr-docs/project/discovery.md
constraints:
  - "Read only: list work items with `ccpr item list --json`, never change or create any here."
---
Determine the starting situation. Performed by the orchestrator directly.

1. List the existing work items with `ccpr item list --json` (the main
   session may read them). If it reports no provider or an error, write
   "work items: not available" under Starting Point and continue; do not
   configure a provider here.
2. Check whether the repo holds any code at all (ignore ccpr's own files,
   config and docs; leave them out when reading the listing, as in 3).
3. Look for existing discovery or concept documents under `docs/` and
   the repo root (list with Bash `ls` or `git ls-files`; then Read enough to say what each covers): file
   names containing discovery, concept, vision, requirements, PRD, brief
   or similar, and a README that describes purpose or goals. Skip
   `.ccpr-docs/project/discovery.md` itself and ccpr's own files: leave out
   `.ccpr-custom/`, `.ccpr-state/` and `.claude/` explicitly: the listing shows them, so leave them out when reading it. A
   document under `.ccpr-docs/project/` that an earlier run wrote is listed, and
   marked "from an earlier run". Do not import or convert anything.
4. Create `.ccpr-docs/project/discovery.md` with the heading `# Discovery` and
   a `## Starting Point` section that says which situation applies
   (greenfield, existing code, existing work items, or a mix), lists
   each document found with its path and one line on what it covers
   (write "none" if nothing was found), and summarises the existing
   tickets briefly -- title, type, state, one line each; write "none" if
   there are none. Before you write the file, replace each secret value and each piece of personal data in everything you put into it, the ticket summary included, by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.

Hand the findings on to the next steps: `analyse-code` needs to know
whether there is code, `interview` needs the documents and the ticket
summary to confirm them with the human.
