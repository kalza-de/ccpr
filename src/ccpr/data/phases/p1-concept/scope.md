---
id: scope
agent: orchestrator
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
outputs:
  - .ccpr-docs/project/concept.md
---
Fix the scope with the human. Performed by the orchestrator directly;
subagents cannot talk to the human and must not create work items.

1. Show the human the features (with priorities) and propose milestones.
   Milestones are project-wide versions, e.g. "v1.0 MVP"; a target date is
   optional and never blocks. Let the human confirm or correct.
2. `scope` may be re-run (e.g. after a failed gate); each sub-step is
   skipped when its result already exists. Before creating anything, check
   what is there:
   - `ccpr milestone list`: skip every confirmed name that already exists
     (a duplicate `milestone add` fails).
   - `ccpr runs --json`: if the run has a bound `work_item`, skip creating
     and binding the epic and use that id for the rest of this step
     (including step 4). This is also the case for a follow-up run that
     started with an epic given; say so in the Scope Decision section.
   - Otherwise `ccpr item list --json`: if an epic created earlier in THIS
     run is still unbound (same title, type epic, open), reuse it instead
     of adding another one, and bind it.
   - A follow-up run (a new version) normally gets its own NEW epic; an
     earlier run's closed epic is never reused.
3. From the main session, in this order (skipping what already exists):
   1. `ccpr milestone add "<name>"` for each confirmed milestone
      (`--target YYYY-MM-DD` if the human gave one).
   2. `ccpr item add --type epic --title "<title>" --priority <priority> --milestone "<MVP milestone>"`
      and note the id it prints.
   3. `ccpr runs bind <epic-id>` (one-time; it mirrors the epic as
      in-progress).
4. If the Starting Point of the discovery lists existing work items, ask
   the human which belong to this epic. Only for those the human names, run
   `ccpr item set <id> --parent <epic-id>`; leave everything else alone.
5. Append a `## Scope Decision` section to `.ccpr-docs/project/concept.md`.
   Before you write the section, replace each secret value and each piece of personal data in it, the human's words and the pasted output included, by its role (for example 'the API token', 'the reporter'); this is the only change to the pasted output. It
   must contain, so a reviewer without Bash or local work-item files can
   check it:
   - the epic id and its milestone by name, and the other milestones;
   - which existing items were attached or left out and why (in the human's
     words);
   - the verbatim output of `ccpr item show <epic-id>` and of
     `ccpr milestone list`, pasted by you in a fenced block.
