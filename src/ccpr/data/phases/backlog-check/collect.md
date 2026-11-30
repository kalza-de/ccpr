---
id: collect
agent: orchestrator
constraints:
  - "Write the item bodies, the git evidence, the batches and the verdicts only to files outside the project: the phase is read-only, and a changed working tree fails its gate."
  - "If no work-item provider is usable, stop and name the `project-setup` recipe to the human."
---
Collect the items to check. Performed by the orchestrator directly.

1. Run `ccpr item list --json`. If it fails because no work-item provider is configured or usable, stop here and tell the human to run the `project-setup` recipe first.
   If it fails with a message that names an item (`has no ccpr mapping` or `has more than one value in`), stop here, show the human the message and tell them to repair the named item. Do not name the `project-setup` recipe for this case.
   After a repair in the tracker, run step 1 again. A repair that changes a project file (the message's `add it to <field>_map in ccpr.config.yml`) fails the `read-only` gate of this phase, because the gate compares the tree against the baseline of the phase. For that repair the human ends the run with `ccpr runs abandon <run> --reason <why>`, repairs, and starts `backlog-review` again with `ccpr runs start backlog-review`; nothing was closed yet at this point.
2. Keep every item whose state is not `done` or `wont-do`. An item in state `resolved` or `in-progress` is kept too.
3. Create the directory `<scratch>/<run>-backlog/` outside the project, where `<run>` is `ccpr status --json`'s `run` field and `<scratch>` is the session's scratch directory, or the system temporary directory when there is none. Everything this phase writes goes there.
4. Write one file per kept item into it: the id, title, type, state, parent, milestone, depends_on and body from the listing. `code-reviewer` has no shell and reads these files. Write one more file named `all-items.md` into the same directory that lists every item of the listing, in every state, with its id, state, parent and title, and an item without a parent shows `none` as its parent.
5. Write the git evidence per item into the item's file: the commits that name the whole item id (`git log --format='%h %s' -E --grep='<id>($|[^0-9])'`, so that `IC-25` does not match `IC-257`), without `--all`, so that commits of unmerged branches give no evidence, and for every repository path the item text names, whether it exists and its last commits (`git log -n 5 --format='%h %s' -- <path>`). Both commands print no author name or email.
6. Split the items into batches by topic: items about the same part of the code, or under the same epic, go together. A batch holds at most 10 items; a topic with more items is split into several batches.
