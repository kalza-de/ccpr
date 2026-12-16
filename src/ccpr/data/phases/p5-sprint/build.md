---
id: build
agent: orchestrator
unattended: true
inputs:
  - .ccpr-docs/project/sprint.md
  - .ccpr-docs/project/architecture.md
outputs:
  - .ccpr-docs/project/sprint.md
---
Build the items of the sprint, one after the other, until none is pickable.
If a human is working with you, tell them first: from here the sprint
worktree is the build's; they should not work in it meanwhile.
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
provider) on whatever branch the main checkout has. So the **main checkout
stays on its base branch (`sprint_base` in `ccpr runs --json`, usually `main`),
and every `ccpr` command is run there, by you, the orchestrator**. The sprint
branch `sprint/<name>` lives in the sprint worktree,
`.ccpr-worktrees/<run-id>` inside the project (`ccpr status --json` names it as
`sprint_worktree`). Code is built in a linked worktree on its own branch,
`item/<id>`, which starts from the sprint branch, and is merged into the sprint
branch in the sprint worktree, never into the base branch: the base branch
receives the whole sprint only when `ccpr decide` merges it. The sprint
document `.ccpr-docs/project/sprint.md` and every state commit stay on the base
branch. The item worktree holds a copy of `.ccpr-state/` that is stale and must
never be used; nobody stages or commits anything under `.ccpr-state/`,
`.claude/`, `.ccpr-custom/` or `ccpr.config.yml`.

ccpr finds the project root through the git common directory, so a bare
`ccpr` typed inside a worktree acts on the main checkout, and so does
`--project <worktree>`. A writing command still refuses while the main
checkout itself has an `item/*` branch checked out. Even so,
subagents never run `ccpr`: they report their result and every question to
you, in their result text, and you run every `ccpr` command (`item resolve`,
`item ask`, ...) yourself. Do not hand the developer `ccpr item resolve`
even though its role may run it.

The worktree goes inside the project, in `.ccpr-worktrees/<id>`. `ccpr init` lists
`.ccpr-worktrees/` in the managed block of `.gitignore`, so git ignores it; the block must be
committed, or `ccpr sprint worktree` refuses and names `ccpr init`.

**Every git command names its directory.** The sprint runner's prompt names
the absolute paths `<project root>` (the main checkout), `<sprint worktree>`
and `<worktree>` (the item's worktree), and the runner allows git only in the
form `git -C <project root> ...`, `git -C <sprint worktree> ...` and
`git -C <worktree> ...`. So every git command in the main checkout runs as
`git -C <project root> ...`, every one in the sprint worktree as
`git -C <sprint worktree> ...`, every one in the item's worktree as
`git -C <worktree> ...`, and none as a bare `git ...`: a bare command follows
the session's working directory, which step 6's `cd` moves into the worktree.
Without the runner, `<project root>` is the path of the main checkout.

## Before each item

1. The main checkout must be on its base branch, clean, with no git
   operation in progress: `git -C <project root> branch --show-current` names the base
   branch (`sprint_base`), and `git -C <project root> status` shows no changes (apart from
   `.claude/agent-memory/`, which the agents write during every session;
   `close-stories` commits it) and no merge, rebase, cherry-pick or revert in progress.
   The sprint worktree must be clean on the sprint branch, with no git operation in
   progress either: `git -C <sprint worktree> branch --show-current` names
   `sprint/<name>` (note it as the sprint branch) and `git -C <sprint worktree> status`
   shows no changes (apart from `.claude/agent-memory/`, which the agents write during
   every session) and no merge, rebase, cherry-pick or revert in progress. If any of
   that is not so, stop the whole step and report it to the human. Never repair it
   yourself.
2. Leftovers of a session that died (only without an item id: with one, exactly
   that item wins and the sprint runner itself parks an item whose session
   ended without a result): run `ccpr item list --sprint "<name>"`.
   Any item of the sprint in `in-progress` or `resolved` that this session
   did not start is such a leftover. Never resume it and never accept it:
   `ccpr item ask <id> "previous session ended in state <state>; branch item/<id> is <merged into the sprint branch | not merged>; needs a human"`
   (`git -C <sprint worktree> branch --merged` also lists a fresh branch with no
   commits of its own; a branch counts as merged only if
   `git -C <sprint worktree> log --merges --grep "(<id>)" --oneline` finds its merge commit). The item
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
3. Prepare the worktree for `<worktree>` = `.ccpr-worktrees/<id>` (inside the project)
   with `ccpr sprint worktree <id> --json`. It creates the worktree on branch
   `item/<id>` starting from the sprint branch, or brings an existing one up to date (a rebase onto the
   sprint branch), and runs `commands.setup` of `ccpr.config.yml` in it.
   With several open runs and no bound session, `ccpr sprint worktree` needs
   `--run <run id>` and exits `2` without it.
   Exit `0`: the worktree is ready at the `worktree` field. When `rebased` is
   true, record the new hashes from `commits`: a rebase rewrites the hashes of
   the commits an earlier sprint recorded. Exit `1`: ask (step 8) with the
   message the command printed and stop with this item. A refusal that names
   the main checkout (a detached HEAD, an `item/*` branch checked out there)
   or the sprint branch stops the whole step, not only this item.
4. Brief `senior-developer` with the item (id, title, body: description,
   acceptance criteria, `## Open Questions`, `## Acceptance Log`), the
   worktree path, the rule above (it runs no `ccpr` command), and: test
   first, one commit per TDD cycle (Conventional Commits), every git command
   in the worktree as `git -C <worktree> status`, `git -C <worktree> add <paths>`,
   `git -C <worktree> commit`, `git -C <worktree> diff` or
   `git -C <worktree> log`, never as `cd <worktree> && git status` (Claude Code
   blocks a `cd` before a git command in a headless session, whatever the
   rules), stage by explicit path (`git -C <worktree> add <paths>`, never
   `git add -A` or `git add .`), `git -C <worktree> status` before every
   commit, never `.ccpr-state/` (except filing an out-of-scope finding in the
   main checkout's `.ccpr-state/inbox/incoming/`, never the worktree's copy), build only this item's
   acceptance criteria and add no scope. It reports back, with any question, in its result.
5. Review loop. Keep one review-round counter per item, at most 3 rounds.
   Brief `code-reviewer` with the output of
   `git -C <sprint worktree> diff refs/heads/<sprint-branch>...refs/heads/item/<id>` and the commit list
   `git -C <sprint worktree> log refs/heads/<sprint-branch>..refs/heads/item/<id>` (it has no shell). Have
   `senior-developer` fix every Critical and Important finding with tests and
   commits of their own, then review again (the next round). A fix for red
   tests belongs to the current round. Brief every fix (a review round, red
   tests, a rejection) with step 4's git form (`git -C <worktree> status`, never
   `cd <worktree> && git status`) and its commit rule. Findings still unresolved after round
   3, or tests still red after round 3: ask with what is open (step 8) and
   stop with this item.
6. Run the project's full test command (`commands.tests` of
   `ccpr.config.yml`) in the worktree as `cd <worktree> && <commands.tests>`,
   with no pipes or redirects (a runner session may run only exactly that). Red: have `senior-developer` fix it
   (part of the current review round, step 5). Green: run `ccpr item resolve <id>`.
7. Acceptance. Brief `qa-tester` (no shell) with the acceptance criteria, the
   diff, the test names and the last full test result, and ask for a verdict
   per criterion.
   - Accepted: first the protected-path check: `git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>`
     must list nothing under `.ccpr-state/`, `.claude/` or `.ccpr-custom/`
     (`.claude/agent-memory/` is no protected path: the agents write it; nor
     is a rule under `.claude/rules/` other than `constitution.md`), and
     not `ccpr.config.yml`. If it
     does, do not merge: ask (step 8) and stop with this item; a human decides.
     Phrase the question as "the branch touches protected paths; see
     `git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>`". Then, in the sprint worktree run
     `git -C <sprint worktree> merge --no-ff -m "<conventional type>: <item title> (<id>)" refs/heads/item/<id>`
     (a merge commit with a message, so no editor opens; do not assume
     fast-forward). On a conflict run `git -C <sprint worktree> merge --abort`, ask "merge
     conflict ..." naming the files (step 8) and stop with this item. After a
     clean merge run `ccpr item accept <id>`; if that command fails, stop the
     whole step and report it (the branch is merged but the item is still
     `resolved`: `close-stories` names it). Then `git -C <project root> worktree remove --force <worktree>`
     (build output may be left in it) and `git -C <sprint worktree> branch -d item/<id>`.
   - Not accepted: before you word the reason, replace each secret value and
     each piece of personal data in the findings and test results it carries
     by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.
     Then `ccpr item reject <id> "<reason>"` (back to
     `in-progress`, the reason goes to `## Acceptance Log`), have
     `senior-developer` fix, review again (step 5), run the tests (step 6),
     resolve, and ask `qa-tester` again. Keep a separate rejection counter,
     at most 3 rejections; the review-round counter is not reset by a
     rejection, so the rounds of step 5 still add up to 3 for the item. Over a
     limit: ask with what is still failing (step 8).
8. Ask instead of guessing, at any point. Before you word the question, replace
   each secret value and each piece of personal data in the test results and
   findings it carries by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.
   Then `ccpr item ask <id> "<question>"`.
   The item goes back to `open` with the question in its ticket; the branch
   and the worktree stay for the next sprint. Stop with this item, record it
   (step 9) and go on. Ask when a decision is not in the ticket, an
   acceptance criterion is unclear, a command is denied, a review, rejection
   or red-test limit is reached, a merge or rebase conflicts, the worktree is
   dirty or inconsistent, or anything else is unclear.
9. Record the item in `.ccpr-docs/project/sprint.md`, whatever happened to it,
   including an item that stopped at any step. In `## Implementation` add one
   entry: the id, done or parked and why, the commits (hash and subject; "no
   commits" if there are none), the test that shows each acceptance
   criterion, and the result of the last full test run (or "not run"). In
   `## Review` add: the review rounds and their findings, the `qa-tester`
   verdict and any rejections (or "not reached"). Create a section the first
   time it is needed. Before you write these entries, replace each secret value and each piece of personal data in the test results, findings and verdicts they carry by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind. Then commit `.ccpr-docs/project/sprint.md` on the base
   branch by explicit path (`git -C <project root> add .ccpr-docs/project/sprint.md`, then
   `git -C <project root> commit -m "docs: sprint record for <id>" -- .ccpr-docs/project/sprint.md`).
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
