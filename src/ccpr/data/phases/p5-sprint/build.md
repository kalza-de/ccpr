---
id: build
agent: orchestrator
unattended: true
inputs:
  - docs/project/sprint.md
  - docs/project/architecture.md
outputs:
  - docs/project/sprint.md
---
Build the items of the sprint, one after the other, until none is pickable.
If a human is working with you, tell them first: from here the checkout is
the build's; they should not work in it meanwhile.
Performed by the orchestrator (the main session): it takes an item, has the
roles build, review and judge it, and moves the item through its states. A
decision nobody recorded, a denied command, anything unclear: ask in the
ticket and stop with this item. Never guess.

**One item per session when told which.** If you were given an item id (the
sprint runner does that, one fresh headless session per item), do exactly
that item, record it (step 9) and stop; do not look for another item and do
not mark the step done. Without an item id (a human is at the keyboard), take
the items one after the other until `ccpr sprint next-item` exits `3`. Only a
session that sees that exit `3` runs `ccpr step done build`.

## The one rule that holds everything together

The engine commits its own state (the run file, the item files of the `files`
provider) on whatever branch is checked out. So the **main checkout stays on
its integration branch (usually `main`), and every `ccpr` command is run
there, by you, the orchestrator**. Code is built in a linked worktree on its
own branch, `item/<id>`. The worktree holds a copy of `.ccpr-state/` that is
stale and must never be used; nobody stages or commits anything under
`.ccpr-state/`, `.claude/`, `.ccpr-local/` or `ccpr.config.yml`.

The session has the main checkout's `ccpr` wrapper on its `PATH`, and that
wrapper finds the project root from its own location, so a bare `ccpr` typed
inside a worktree still acts on the main checkout (the relative
`.ccpr/bin/ccpr` does not exist there: the worktree's `.ccpr` submodule is
empty); only
`--project <worktree>` would commit state on the item branch, and a writing
command refuses that while an `item/*` branch is checked out. Even so,
subagents never run `ccpr`: they report their result and every question to
you, in their result text, and you run every `ccpr` command (`item resolve`,
`item ask`, ...) yourself. Do not hand the developer `ccpr item resolve`
even though its role may run it.

The worktree goes outside the project tree, next to it:
`../<project-folder>.worktrees/<id>` (nothing needs a `.gitignore` entry).

## Before each item

1. The main checkout must be on its integration branch, clean, with no git
   operation in progress: `git branch --show-current` names a branch (note
   its name as the integration branch; do not assume `main`), and
   `git status` shows no changes (apart from `.claude/agent-memory/`, which the
   agents write during every session; `close-stories` commits it) and no merge,
   rebase, cherry-pick or revert in progress. If any of that is not so, stop the whole step and report it
   to the human. Never repair it yourself.
2. Leftovers of a session that died (only without an item id: with one, exactly
   that item wins and the sprint runner itself parks an item whose session
   ended without a result): run `ccpr item list --sprint "<name>"`.
   Any item of the sprint in `in-progress` or `resolved` that this session
   did not start is such a leftover. Never resume it and never accept it:
   `ccpr item ask <id> "previous session ended in state <state>; branch item/<id> is <merged into the integration branch | not merged>; needs a human"`
   (`git branch --merged` also lists a fresh branch with no commits of its own;
   a branch counts as merged only if `git log --merges --grep "(<id>)" --oneline`
   finds its merge commit). The item
   goes back to `open`, parked; `close-stories` names it for the human.

## For each item

If a `ccpr item ask`, `item set`, `item resolve`, `item accept` or `item reject`
command itself fails (non-zero exit), stop the whole step and report the
error to the human. Never go back to step 1 after a failed `ccpr` write:
the item would be picked again in the same state.

1. Run `ccpr sprint next-item --json`. Exit `0`: the `item` field is the next
   one (or the item you were given). Exit `3`: nothing is pickable; the
   `remaining` list says why for each unfinished item. Go to "Done".
2. Take the item: `ccpr item set <id> --state in-progress`.
3. Prepare the worktree for `<worktree>` = `../<project-folder>.worktrees/<id>`.
   Look at `git branch --list item/<id>` and `git worktree list`:
   - Neither the branch nor the worktree exists: `git worktree add -b item/<id> <worktree> <integration-branch>`.
   - The branch exists, the worktree does not (a parked item whose worktree
     was removed): `git worktree add <worktree> item/<id>`, then rebase as below.
   - The worktree exists without the branch: inconsistent. Ask (step 8) and
     stop with this item.
   - Both exist (a parked item): if `cd <worktree> && git status --porcelain`
     shows anything (uncommitted or untracked files), ask and stop with this
     item. Otherwise `cd <worktree> && git rebase <integration-branch>`. If the
     rebase stops on a conflict, `cd <worktree> && git rebase --abort`, ask and stop
     with this item. A rebase rewrites the hashes of the commits an earlier
     sprint recorded; record the new ones.
4. Brief `senior-developer` with the item (id, title, body: description,
   acceptance criteria, `## Open Questions`, `## Acceptance Log`), the
   worktree path, the rule above (it runs no `ccpr` command), and: test
   first, one commit per TDD cycle (Conventional Commits), stage by explicit
   path (`git add <paths>`, never `git add -A` or `git add .`), `git status`
   before every commit, never `.ccpr-state/` (except filing an out-of-scope finding in the
   main checkout's `.ccpr-state/inbox/incoming/`, never the worktree's copy), build only this item's
   acceptance criteria and add no scope. It reports back, with any question,
   in its result.
5. Review loop. Keep one review-round counter per item, at most 3 rounds.
   Brief `code-reviewer` with the output of
   `git diff <integration-branch>...item/<id>` and the commit list
   `git log <integration-branch>..item/<id>` (it has no shell). Have
   `senior-developer` fix every Critical and Important finding with tests and
   commits of their own, then review again (the next round). A fix for red
   tests belongs to the current round. Findings still unresolved after round
   3, or tests still red after round 3: ask with what is open (step 8) and
   stop with this item.
6. Run the project's full test command (`commands.tests` of
   `ccpr.config.yml`) in the worktree as `cd <worktree> && <commands.tests>`,
   with no pipes or redirects (a runner session may run only exactly that). Red: have `senior-developer` fix it
   (part of the current review round, step 5). Green: run `ccpr item resolve <id>`.
7. Acceptance. Brief `qa-tester` (no shell) with the acceptance criteria, the
   diff, the test names and the last full test result, and ask for a verdict
   per criterion.
   - Accepted: first the protected-path check: `git diff --name-only <integration-branch>...item/<id>`
     must list nothing under `.ccpr-state/`, `.claude/` or `.ccpr-local/`
     (`.claude/agent-memory/` is no protected path: the agents write it), and
     neither `ccpr.config.yml` nor `.ccpr` (the submodule pointer). If it
     does, do not merge: ask (step 8) and stop with this item; a human decides.
     Phrase the question as "the branch touches protected paths; see
     `git diff --name-only <integration-branch>...item/<id>`". Then, in the main checkout run
     `git merge --no-ff -m "<conventional type>: <item title> (<id>)" item/<id>`
     (a merge commit with a message, so no editor opens; do not assume
     fast-forward). On a conflict run `git merge --abort`, ask "merge
     conflict ..." naming the files (step 8) and stop with this item. After a
     clean merge run `ccpr item accept <id>`; if that command fails, stop the
     whole step and report it (the branch is merged but the item is still
     `resolved`: `close-stories` names it). Then `git worktree remove --force <worktree>`
     (build output may be left in it) and `git branch -d item/<id>`.
   - Not accepted: `ccpr item reject <id> "<reason>"` (back to
     `in-progress`, the reason goes to `## Acceptance Log`), have
     `senior-developer` fix, review again (step 5), run the tests (step 6),
     resolve, and ask `qa-tester` again. Keep a separate rejection counter,
     at most 3 rejections; the review-round counter is not reset by a
     rejection, so the rounds of step 5 still add up to 3 for the item. Over a
     limit: ask with what is still failing (step 8).
8. Ask instead of guessing, at any point: `ccpr item ask <id> "<question>"`.
   The item goes back to `open` with the question in its ticket; the branch
   and the worktree stay for the next sprint. Stop with this item, record it
   (step 9) and go on. Ask when a decision is not in the ticket, an
   acceptance criterion is unclear, a command is denied, a review, rejection
   or red-test limit is reached, a merge or rebase conflicts, the worktree is
   dirty or inconsistent, or anything else is unclear.
9. Record the item in `docs/project/sprint.md`, whatever happened to it,
   including an item that stopped at any step. In `## Implementation` add one
   entry: the id, done or parked and why, the commits (hash and subject; "no
   commits" if there are none), the test that shows each acceptance
   criterion, and the result of the last full test run (or "not run"). In
   `## Review` add: the review rounds and their findings, the `qa-tester`
   verdict and any rejections (or "not reached"). Create a section the first
   time it is needed. Then commit `docs/project/sprint.md` on the integration
   branch by explicit path (`git add docs/project/sprint.md`, then
   `git commit -m "docs: sprint record for <id>" -- docs/project/sprint.md`).
   The sprint list and the tracker state files are committed by the engine
   itself; do not commit them.

## Done

Only when `ccpr sprint next-item` found nothing pickable (exit `3`). If no
item was built at all, `## Implementation` and `## Review` do not exist yet:
create both with "no item was built" and the reasons `ccpr sprint next-item`
printed, so the sprint document is complete. Then mark the step done with
`ccpr step done build`, which commits the sprint document if it changed. Items that are not done
stay as they are (open with their questions, or `in-progress`);
`close-stories` shows them to the human.
