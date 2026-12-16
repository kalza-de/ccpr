---
id: transfer
agent: orchestrator
constraints:
  - "Carry out only what the human decided. Resolve an entry only after its target exists."
  - "An instinct follows the `reflect` step of the `retro` phase: its rules, targets and commit form apply unchanged."
---
Carry out the human's decisions and close each entry. Performed by the
orchestrator in the main session: subagents do not run
`ccpr inbox resolve`. Before you write an item body, a rule or a rejection reason, replace each secret value and each piece of personal data in the finding and the human's words by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.

1. **Work item**: `ccpr item add --type <type> --title "<title>" --priority <priority> [--parent <epic-id>] [--milestone "<name>"] --body-file <file>`
   (the file holds the finding's
   summary, location and the entry id). Then
   `ccpr inbox resolve <entry-id> --ref <item-id>`.
   The command carries `--parent <epic-id>` and `--milestone "<name>"` when the human chose them
   and omits a flag the human left empty.
2. **Instinct**: write and commit it as described in step 3 of
   `retro/reflect` (agent `MEMORY.md` under `## Instincts` or
   `.claude/rules/<topic>.md`, its own commit with an `Instinct:`
   trailer). Then `ccpr inbox resolve <entry-id> --ref <commit>` with the
   short hash.
3. **Constitution rule**: write the rule the human confirmed, in their
   wording, into `.claude/rules/constitution.md` under `## Must` or
   `## Should` as `- C<n>: <one sentence>` (Write/Edit, main session). `<n>` is
   the next free id: one more than the highest id that ever appeared in the
   file, including rules since removed, read with
   `git log -p --format= -- .claude/rules/constitution.md`; ids are never
   reused. No file yet: create it as the `constitution` step of the `setup` phase shows. It
   is its own commit, by explicit path:
   `git add -- .claude/rules/constitution.md`, then
   `git commit -m "docs: add constitution rule C<n>" -- .claude/rules/constitution.md`.
   Then `ccpr inbox resolve <entry-id> --ref <commit>` with the short hash.
4. **Rejected**: `ccpr inbox resolve <entry-id> --reject "<reason>"`, the
   reason in the human's words.
5. `ccpr inbox` must now list nothing open, and nothing may wait in
   `incoming/` (it prints a notice if so: `ccpr inbox ingest` first).
   If it prints `inbox: cannot read <path> -- repair it`, an inbox path
   cannot be read and the counts may be too low: repair that path with the
   human first, because the gate fails on it too.
   If it prints `stuck in incoming/`, a file there cannot be ingested: repair or
   remove it by hand with the human first, because the gate fails on it too.
   If it prints `inbox: invalid entry <paths> -- see why with ...`, a file in
   `entries/` is not a valid entry: run `ccpr check .ccpr-state/inbox/entries`
   for the reason and repair or delete that file with the human first, because
   the gate fails on it too.
   Only then run `ccpr gate`: with an open entry it cannot pass. Left
   unjudged it exits 0 with a pending verdict, which is not a pass; with
   the manual criterion judged (`ccpr gate-manual`) it records a failed attempt, and three in a
   row open a decision.
