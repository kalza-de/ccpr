---
id: constitution
agent: orchestrator
outputs:
  - .claude/rules/constitution.md
constraints:
  - "Write only .claude/rules/constitution.md, and only rules the human confirmed one by one. Never invent a rule, never fill a gap with a guess."
  - "A legal regime (GDPR, ...) is never a rule: it belongs to `regulatory:` in ccpr.config.yml, written through `ccpr config write` in the setup steps."
  - "Rule ids are stable and never reused, not even the id of a rule the human removed."
---
Write down, with the human, the project's constitution: the few rules this
project decides on top of the law, which every agent works under and which
reviews check. Performed by the orchestrator directly. The file is
`.claude/rules/constitution.md`; Claude Code loads it into the orchestrator
by itself, the `SubagentStart` hook hands its rules to every subagent, and
the review phases check that no baseline rule and no Must rule is broken. Only the human changes
it; a subagent is asked not to write it, and a change by a phase with subagents fails the gate criterion `unchanged`.
The baseline rules ccpr ships (no secret in a committed file or commit
message; personal data in user-local files only) already apply to every
project: they are not asked here and not copied into the file.

1. Say what this is, in two sentences, before asking anything:
   - The constitution holds what **this project** decides on top of the
     baseline: the answer to whether the repository is public, and any
     rules of its own. A legal regime that applies
     (e.g. GDPR) is not a rule: it goes to `regulatory:` in
     `ccpr.config.yml`, which the `ask` step already settled, and the gates
     check it from there. A Must rule says what the project does beyond that.
   - **Must** rules are never broken; a review that finds one broken fails.
     **Should** rules are advice a review may note. Few, concrete rules
     beat many vague ones.
2. Read `.claude/rules/constitution.md` if it exists. This is a re-run of
   project-setup then: show the human the current rules and keep their ids.
   Compare each existing Must rule with the baseline rules B1 and B2 in
   the package's `src/ccpr/data/baseline/rules.md`. A rule that only repeats a baseline
   rule is shown with the proposal "drop it, the baseline already covers
   it". This step never drops a rule by itself: the human decides in step 5.
   A dropped id is never reused. This repository's C1 and C5 are the
   example.
3. Derive candidates from what exists, and show each with its source path:
   the code and dependency manifests (licences, hosting hints such as
   Dockerfiles or CI config), `.ccpr-docs/project/stack.md` if
   present, existing ADRs and other documents under `docs/`. A project
   without any of this has no candidates: that is fine, go to step 4. A
   candidate is a suggestion, never a rule yet.
4. Ask two things, in this order, with the matching candidates from step 3
   beside them:
   - 4a. **Public repo.** Take the answer from the `ask` step's selection
     round (its "Public repo" answer, kept only in this conversation). Only
     if the conversation holds none (a re-run, or this step run alone), ask
     it here as an interactive selection. Offer it with the options "Public
     repository" and "Not public". Yes proposes one candidate rule, as Must:
     "No hostname, IP address, URL or port of internal infrastructure
     appears in a committed file or commit message." It is confirmed in
     step 5 like any other rule. No proposes no rule: an internal project
     may configure internal URLs. On a re-run, if an existing Must rule
     already covers internal hostnames, IP addresses, URLs or ports, show it
     and propose no second rule.
   - 4b. **Extras.** One optional question: whether this project needs rules
     of its own beyond the baseline and the public-repo answer, as a
     selection with "No extra rules" (the default, one click) and "Add a
     rule". "Add a rule" is followed by the rule as free text. Show the
     candidates from step 3 beside it. Each rule the human names goes into
     step 5. Nothing is written that the human did not confirm.
5. Confirm each rule one by one, like the stack rules in
   the `apply` step of the `specialize` phase: show the rule as one sentence (at most 200
   characters, checkable by reading a diff or a commit message), ask Must,
   Should, edit or drop. Nothing the human did not confirm is written.
   This covers the rule proposed in 4a, the rules named in 4b and the drop
   proposals of step 2.
   On a re-run, ask the same for each existing rule; a removed rule is
   deleted from the file.
6. Number the new rules `C<n>`. An id is never reused: take one more than
   the highest id that ever appeared in the file, which includes rules since
   removed. Read it from the history, not only from the current file:
   `git log -p --format= -- .claude/rules/constitution.md`, and search it for
   `C<n>`; no history yet means start at `C1`. Existing ids stay as they are.
7. Write `.claude/rules/constitution.md` (Write/Edit, main session). The
   format is fixed, one rule per bullet `- C<n>: <one sentence>`, the headings
   exactly as shown:

   ```
   # Constitution

   Decided by the human; only the human changes this file. Rule ids are
   stable and never reused.

   ## Must

   - C1: <one sentence>

   ## Should

   - C2: <one sentence>
   ```

   If the human confirmed no rules, the result is the same file with both
   headings and nothing under them: it still exists, so a later run and the
   definition of done can tell "decided: no rules" from "never asked".
8. Re-read the file and show it to the human. Do not commit it: `ccpr step
   done constitution` commits the file (and only it) when it changed.
