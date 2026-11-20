"""Every sentence of every paragraph, list item, table row and criterion text that the sprint-worktree change
added or changed in the step texts, the recipe, the handbook, the concept and ADR 0012: each block is listed
sentence by sentence, and each listed sentence must still be in its block. A later run may add sentences to a
block; removing or editing a listed sentence fails here.
"""

from pathlib import Path

import pytest

from _text_pins import find_block

REPO_ROOT = Path(__file__).resolve().parent.parent

BLOCKS = [
    (
        "docs/adr/0012-sprint-item-worktrees.md",
        "[ADR 0013](0013-one-worktree-per-run.md) decision 7 moved the sprint into a worktree; this addendum records",
        0,
        [
            "[ADR 0013](0013-one-worktree-per-run.md) decision 7 moved the sprint into a worktree; this addendum records what changed here.",
            "The decisions of this record about items stand.",
        ],
    ),
    (
        "docs/adr/0012-sprint-item-worktrees.md",
        "`ccpr sprint start` creates `<project>.worktrees/<run id>` on a new branch `sprint/<name>` from the branch",
        0,
        [
            "`ccpr sprint start` creates `<project>.worktrees/<run id>` on a new branch `sprint/<name>` from the branch checked out in the main checkout, runs `commands.setup` there and records `sprint_worktree` in the run file (left out while false).",
            "The main checkout stays on its base branch (`sprint_base`) and the engine's state, the sprint document and every document a step commits stay on it.",
        ],
    ),
    (
        "docs/adr/0012-sprint-item-worktrees.md",
        'The "integration branch" of this record is `sprint/<name>` in the sprint worktree: `ccpr sprint worktree',
        0,
        [
            'The "integration branch" of this record is `sprint/<name>` in the sprint worktree: `ccpr sprint worktree <id>` takes `--run`, branches the item from the sprint branch of that run and rebases it onto it, and the build merges an accepted item there with `git -C <sprint worktree> merge`.',
        ],
    ),
    (
        "docs/adr/0012-sprint-item-worktrees.md",
        "The sprint's range is `main..sprint/<name>` (diff `main...sprint/<name>`), so a base that `close-stories` merged",
        0,
        [
            "The sprint's range is `main..sprint/<name>` (diff `main...sprint/<name>`), so a base that `close-stories` merged in is not in it.",
            "`close-stories` lands the base branch with `ccpr runs land`; the `sprint-branch` criterion asks for the landed sprint worktree and leaves out what the phase commits on the base itself.",
        ],
    ),
    (
        "docs/adr/0012-sprint-item-worktrees.md",
        "`ccpr decide` merges the sprint branch into the base branch with `--no-ff` from the main checkout, records the",
        0,
        [
            "`ccpr decide` merges the sprint branch into the base branch with `--no-ff` from the main checkout, records the decision, removes the worktree without `--force` and deletes the branch;",
            "`discard-sprint`, an abort and `runs abandon` remove the worktree and keep the branch.",
        ],
    ),
    (
        "docs/adr/0012-sprint-item-worktrees.md",
        "A writing command refuses while the main checkout has a `sprint/*` branch checked out, except for an open run",
        0,
        [
            "A writing command refuses while the main checkout has a `sprint/*` branch checked out, except for an open run that started its sprint there before this change, which finishes the old way (ADR 0013 decision 9).",
            "The sprint branch checked out in the main checkout, described above, is history for every other run.",
        ],
    ),
    (
        "docs/concept.md",
        "| Exit criterion | A typed check at the end of a phase: a file, a command, a review, a human confirmation, a work-item state, an empty inbox, the sprint branch landed in its worktree, or unchanged paths. |",
        0,
        [
            "| Exit criterion | A typed check at the end of a phase: a file, a command, a review, a human confirmation, a work-item state, an empty inbox, the sprint branch landed in its worktree, or unchanged paths. |",
        ],
    ),
    (
        "docs/concept.md",
        "**Quarantine through a sprint branch.** `ccpr sprint start` creates `sprint/<n>` in a worktree of its own,",
        0,
        [
            "**Quarantine through a sprint branch.** `ccpr sprint start` creates `sprint/<n>` in a worktree of its own, `<project>.worktrees/<run id>`, from the branch that is checked out (recorded as the run's `sprint_base`); the main checkout stays on that base branch, where the engine commits its state.",
            "Items merge into the sprint branch in that worktree after their own checks; dependent items start from there and see their predecessors' code.",
            "Only the whole sprint goes to the base branch, at the sprint's end: `close-stories` first runs `ccpr runs land`, which merges the base branch into the sprint branch, an engine-checked criterion of the sprint gate (`sprint-branch`) fails until the sprint branch has what the base changed in code (what the phase itself commits on the base does not count), so the gate covers the sprint's review range `<base>..sprint/<n>` (protected paths, tests, holistic review), which a base merged in does not reach, and the human's `ccpr decide` is the approval: it merges the sprint branch into the base with `--no-ff` from the main checkout, then removes the sprint worktree and deletes the branch.",
            "A run that started its sprint before this layout keeps the sprint branch checked out in the main checkout and finishes the old way.",
        ],
    ),
    (
        "docs/concept.md",
        "**Discarding a sprint.** The three outcomes of a sprint are merge, fix on the",
        0,
        [
            "**Discarding a sprint.** The three outcomes of a sprint are merge, fix on the sprint branch and run the gate again, or discard.",
            "`ccpr decide <id> discard-sprint` records the decision on the base branch, starts the iteration again, removes the sprint worktree and keeps `sprint/<n>`; deleting the sprint branch is the human's step.",
            "The tracker is not quarantined: the engine lists the items already `done` there.",
            "With the `youtrack` provider they stay `done` and the human cleans up; with the `files` provider they are committed on the base branch and keep their state.",
            "`abort` of a three-failure decision and `ccpr runs abandon` close the run on the base branch and remove the sprint worktree; the sprint branch is kept.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "The session-start hook exports `CCPR_SESSION_ID`; in a plain terminal it is",
        0,
        [
            "The session-start hook exports `CCPR_SESSION_ID`; in a plain terminal it is not set.",
            "`--run` only matters for commands that act on an existing run: `status`, `next`, `step done`, `outcome`, `gate`, `gate-manual`, `decide`, `runs bind` and `sprint start|worktree|next-item|run`.",
            "Everywhere else it is accepted and ignored (`runs`, `runs start`, `runs select`, `runs abandon`, `inbox`, `item`, `milestone`, `roadmap`, `sprint list`).",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "the branch of a work item (`item/<id>`), of a run (`run/<run id>`) or of a sprint (`sprint/<name>`) is checked",
        0,
        [
            "the branch of a work item (`item/<id>`), of a run (`run/<run id>`) or of a sprint (`sprint/<name>`) is checked out in the project root.",
            "The engine commits state on the checked-out branch, so run it in the main checkout; a run in a worktree builds in its own worktree and leaves the main checkout on its branch.",
            "A bare `ccpr` in an item or run worktree, or with `--project <worktree>`, acts on the main checkout (the project root is the parent of the git common dir) and is refused only when the main checkout itself has an `item/<id>`, `run/<run id>` or `sprint/<name>` branch checked out.",
            "The message names the branch and says to switch the main checkout back to the integration branch first.",
            "An open run that started its sprint before the sprint moved into its own worktree (its run file has a sprint and no `sprint_worktree`) finishes the old way with its sprint branch checked out in the main checkout, so that checkout is not refused while such a run is open.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "For a run whose sprint lives in its own worktree (see [`ccpr sprint start`](#ccpr-sprint-start)), the text has the line",
        0,
        [
            "For a run whose sprint lives in its own worktree (see [`ccpr sprint start`](#ccpr-sprint-start)), the text has the line `sprint worktree: <path>` after `run base:` and `--json` has `sprint_worktree` with that path.",
            "Both are left out while the run has no sprint worktree.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "`--json` has `review_range` with `base` and `head`, and the text has the line `review range: <base>..<head>`,",
        0,
        [
            "`--json` has `review_range` with `base` and `head`, and the text has the line `review range: <base>..<head>`, right after the `worktree:` line when there is one, else after `run base:`.",
            "A review reads the commits `<base>..<head>` and the diff `<base>...<head>`.",
            "For a run without a worktree it is `run_base..HEAD`: `base` is the run base and `head` is `HEAD`.",
            "For a run in a worktree it is the commits on `run/<run id>` that the branch checked out in the main checkout does not reach (`base` is `refs/heads/<that branch>`, `head` is `refs/heads/run/<run id>`), so commits that another run lands on that branch while this run is paused, or that a pull brings in during the run, are not in it.",
            "For a run whose sprint lives in its worktree it is the commits on `sprint/<name>` that the branch checked out in the main checkout does not reach (`head` is `refs/heads/sprint/<name>`), so a base that `ccpr runs land` merged into the sprint branch is not in it either.",
            "When the main checkout is on a detached HEAD or has a `run/*`, `sprint/*` or `item/*` branch checked out, or when the run branch of a run in a worktree, or the sprint branch of a sprint in its worktree, does not exist, the range cannot be determined: `ccpr status` still exits `0` and shows everything else, `--json` has `review_range` as `null` and `review_range_error` with the reason and the way out, and the text has `review range: cannot be determined -- <reason and way out>` in place of the range.",
            "A run without a worktree is not affected.",
            "The review's `base_commit` is the output of `git merge-base <base> <head>`: the run base for a run without a worktree, the fork point of the run branch for a run in a worktree.",
            "For a run in a worktree, or with its sprint in one, whose integration branch does not contain the run's start commit (`run_base`), `--json` also has `review_range_warning` with the reason and the way out and the text has `review range warning: <text>` right after the `review range:` line; the range is still shown, and the review shows the warning to the human, who confirms the range or switches the main checkout first.",
            "A run without a worktree, without a run base or with an undeterminable range has none.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "For a run whose sprint lives in its worktree the same happens with `sprint/<name>` in the sprint worktree:",
        0,
        [
            "For a run whose sprint lives in its worktree the same happens with `sprint/<name>` in the sprint worktree: it brings the base branch into the sprint branch, with the message `Merge branch '<base>' into sprint/<name>`, and the output names that worktree.",
            "`close-stories` runs it for the sprint.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "An open run that loads is closed like an abort",
        0,
        [
            "An open run that loads is closed like an abort (`chore(ccpr): <run> abandon`, `result: abandoned`), its work item goes back to `open` under the abort rules, and session bindings are removed.",
            "On the run's sprint branch (a run that started its sprint in the main checkout) it closes the run there without the tracker update, checks out the base branch, closes the run there in one more commit and only then resets the work item on the base branch (with the `files` provider the base branch gets the close commit and the item commit), with the refusals and the way out of a failure that `decide ... abort` has;",
            "`sprint/<name>` is kept.",
            "A run whose sprint is in its worktree is closed on the base branch, and the sprint worktree is removed without force: one with uncommitted work stays and is named, and `sprint/<name>` is kept.",
            "On another branch, while a `sprint/*` branch still shows the run as open, the output (and `--json`, under `sprint_branches_open`) names it: the run is closed on the current branch, the sprint branch can be deleted.",
            "If the sprint branches cannot be read, the abandon stands (exit 0) and the output says so with the reason (`--json`: `sprint_branches_error`, present only then).",
            "`--json` prints `run`, `closed`, `sprint_close` and `sprint_branches_open` (for a deleted run file: `run`, `closed`, `work_item`).",
            "A run file that does not load is deleted instead (a commit if tracked, plain removal if not) and the tracker is not touched.",
            "An already closed run is refused.",
            "In the first case, a run with a work item needs a configured, reachable tracker.",
            "What each outcome leaves behind: [ending a run](ending-a-run.md).",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "| Repeat (after a `repeat: per-sprint` gate passed) | `next-iteration`, `phase-complete`, and `discard-sprint` while the run has a sprint |",
        0,
        [
            "| Repeat (after a `repeat: per-sprint` gate passed) | `next-iteration`, `phase-complete`, and `discard-sprint` while the run has a sprint |",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "A repeat decision of a sprint in its worktree (`sprint_worktree`, see",
        0,
        [
            "A repeat decision of a sprint in its worktree (`sprint_worktree`, see [`sprint start`](#ccpr-sprint-start)) is taken in the main checkout, which stays on the base branch (`sprint_base`).",
            "`next-iteration` and `phase-complete` merge `sprint/<name>` into the base branch with `git merge --no-ff` from the main checkout, without switching it, record the decision there, then remove the sprint worktree without `--force` and delete the merged branch with `git branch -d`; a failure after the merge never undoes it.",
            "Before it writes anything it exits `1` and changes nothing when the main checkout is not on the base branch, is dirty or in the middle of a git operation, or when the sprint worktree is missing, has another branch checked out, has a merge in progress or has uncommitted changes; each message ends with `deciding merges sprint/<name> into '<base>'`.",
            "A merge that conflicts is aborted, nothing is recorded, and the error names `ccpr runs land` and deciding again.",
            "If recording the decision fails after the merge, it exits `1` with `decision <id> could not be recorded: ... the merge stays; fix the cause, then decide again`, and deciding again goes on from the merge.",
            "A worktree or branch that could not be removed is named in the output and under `worktree_close` (`--json`).",
            "The old layout, below, applies to the other runs.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "A repeat decision of a sprint that recorded its base branch (`sprint_base`) but no `sprint_worktree` (its sprint",
        0,
        [
            "A repeat decision of a sprint that recorded its base branch (`sprint_base`) but no `sprint_worktree` (its sprint branch is checked out in the main checkout) must be taken on the sprint branch and then also merges the sprint.",
            "On any other checkout it exits `1` with `the checkout is on '<branch>' (or: detached HEAD), not on the sprint branch sprint/<name> -- check out sprint/<name> (git checkout sprint/<name>), then decide again; deciding merges sprint/<name> into '<base>'`, and nothing is written.",
            "On the sprint branch `decide` records the decision (its commit lands on the sprint branch), checks out the base branch and runs `git merge --no-ff` of `sprint/<name>` into it, so the base ends with the decision's run state.",
            "The sprint branch is kept.",
            "Before it writes anything it refuses (`the checkout has uncommitted changes ...`, `the base branch '<base>' is not merged into sprint/<name> -- merge it first ...`, or a git operation in progress), so the merge cannot conflict.",
            "If checking out the base or the merge fails after the decision was recorded, it exits `1` with `decision <id> is recorded on sprint/<name>, but checking out|merging '<base>' failed ...",
            "Finish by hand: ...`; nothing is undone and the message names the checked-out branch and the git commands to finish.",
            "A run without `sprint_base` records the decision as before, on whatever branch is checked out.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "`discard-sprint` (only offered while the run has a sprint) of a sprint in its worktree merges nothing: it",
        0,
        [
            "`discard-sprint` (only offered while the run has a sprint) of a sprint in its worktree merges nothing: it records the decision on the base branch, starts the iteration again, removes the sprint worktree without force (one with uncommitted work stays and is named, under `worktree_close`) and keeps `sprint/<name>`.",
            "The output (and `--json`, under `discarded`) lists the sprint's items already `done` in the tracker: with the `youtrack` provider they stay `done` there and you clean them up; with the `files` provider they are committed on the base branch and keep their state, so you reopen what should be built again.",
            "For a run that started its sprint in the main checkout, `discard-sprint` is taken on the sprint branch like the other two, with the same refusals except that the base need not be merged into the sprint branch.",
            "It records the decision on `sprint/<name>` and checks out the base branch; the base gets no commit and the sprint branch is kept (deleting it is up to you).",
            "Off the sprint branch it exits `1` and names `git checkout sprint/<name>`.",
            "The output (and `--json`, under `discarded`) lists the sprint's items already `done` in the tracker.",
            "With the `youtrack` provider they stay `done` there and you clean them up; with the `files` provider they went with the branch and the base shows their state from before the sprint, but the sprint's entry in `.ccpr-state/sprints.yml` stays on the base.",
            "If the checkout fails after the record it exits `1` with how to finish by hand.",
            "Details: [ending a run](ending-a-run.md).",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "It also creates the sprint worktree `<project>.worktrees/<run id>` on a new branch `sprint/<sprint name>`",
        0,
        [
            "It also creates the sprint worktree `<project>.worktrees/<run id>` on a new branch `sprint/<sprint name>` (whitespace in the name becomes `-`: `sprint/APP-Sprint-3`), started from the branch that is checked out in the main checkout, runs `commands.setup` in it, and records `sprint_worktree` and that branch as `sprint_base` in the run file; the main checkout stays on the base branch, where the run-file commit lands.",
            "`--json` and the plain output name the worktree (`sprint_worktree`).",
            "Checked before anything is created: the main checkout must be on a branch (not a detached HEAD), clean (changes under `.claude/agent-memory/` do not count), without a git operation in progress, and not on an `item/*` or `sprint/*` branch, and the run must not build in a worktree of its own.",
            "If the sprint exists by then but its worktree cannot be made (invalid name, branch already exists, something at the path, a failing setup), nothing is recorded and the error names the sprint to remove from the sprint list; if only recording fails, the worktree and branch are removed again.",
            "With `files` it commits twice (`sprints.yml`, then the run file, both on the base branch); with `youtrack` the sprint is created in the tracker and only the run file is committed.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "ccpr sprint worktree <id> [--project <dir>] [--run <run-id>] [--json]",
        0,
        [
            "ccpr sprint worktree <id> [--project <dir>] [--run <run-id>] [--json]",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "Prepares the worktree of item `<id>` for the sprint build and runs the",
        0,
        [
            "Prepares the worktree of item `<id>` for the sprint build and runs the project's `commands.setup` in it.",
            "The integration branch is the sprint branch `sprint/<name>` of the selected run (`--run`, else auto-selected like every command that acts on a run) while its sprint lives in its worktree; for a run without a sprint worktree (its sprint branch is checked out in the main checkout, or it has no sprint) and for a project without an open run it is the branch checked out in the main checkout.",
            "The worktree is `<project>.worktrees/<id>` next to the project, on branch `item/<id>`.",
            "A sprint branch that does not exist is refused with exit `1`, nothing changed, and the message names the command that restores it.",
            "Refused with exit `1`, nothing changed, on a detached HEAD or with an `item/*` branch checked out in the main checkout, and for an id other than letters, digits, `.`, `_` and `-`.",
            "Four cases:",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "It refuses before starting anything unless a `claude` binary is found, a config",
        0,
        [
            "It refuses before starting anything unless a `claude` binary is found, a config exists (else exit `2`), the run is open at a step that declares `unattended: true` (in the shipped recipes, only the software-project build step), a sprint is recorded, the tracker can write `open`, `in-progress`, `resolved` and `done` (for `youtrack`, `state_map` needs an entry for each;",
            "`resolved` must be non-terminal), the main checkout is on a branch, clean (changes under `.claude/agent-memory/` do not count) with no git operation and no `item/*` branch, and the installed ccpr can continue the run.",
            "It also refuses while a session marker (`session.json` under the runner's local directory) names a process group that is still alive, naming the pid and the item.",
            "If the marker's session is gone (the earlier runner was killed), it first re-runs the checks that follow a session over `head_before..HEAD` and removes the marker when they are clean, else it refuses with the reason and keeps the marker.",
            "The checkout must be on the marker's `start_branch` (a marker written by an older version has none, and the current branch is taken instead); on another branch it refuses with `the main checkout is on '<current>', the runner started on '<start_branch>'`.",
            "A marker it cannot read or parse is refused too, naming the file.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "Each session is a headless `claude -p` run in the project root with",
        0,
        [
            "Each session is a headless `claude -p` run in the project root with `--permission-mode acceptEdits` (never a bypass mode) and an allow-list built per session, in which every git rule names an exact directory, `git -C <path> <subcommand>`, and none has a `*` before the subcommand (Claude Code's `*` spans several words, so `git -C * status` would also match `git -C <dir> -c <option> status`).",
            "Each rule is allowed bare and with arguments.",
            "An item session gets `ccpr`, `git -C <worktree>` with `status`, `add`, `commit`, `diff` or `log`, `git -C <sprint worktree>` with `status`, `diff`, `log`, `merge`, `branch --merged`, `branch --show-current` or `branch -d`, `git -C <project root>` with `status`, `add`, `commit`, `branch --show-current` or `worktree remove`, `cd` and the project's test command.",
            "For a run without a sprint worktree the sprint worktree is the project root.",
            "The closing session gets `ccpr` and read-only git on the project root: `git -C <project root>` with `status`, `log` or `diff`, no worktree rule and no writing git.",
            "There is no bare `git ...` rule, because a bare command follows the session's working directory, which `cd <worktree> && <tests>` moves.",
            "A path that is reached through a symlink (`/tmp` is `/private/tmp` on macOS) gets a rule for the path as the runner has it and for its realpath.",
            "A path that the shell would quote (one with a space, for example) also gets its rules with the path in double quotes and in single quotes; a path holding a double quote, `$`, a backtick or a backslash gets no double-quoted form, and a path holding a single quote gets no single-quoted form.",
            "Apart from those quoted forms, paths are put into the rules unescaped, so a path with glob characters, a comma or a parenthesis may leave a rule not matching and the session parked.",
            "The prompt names the exact project root (and, in an item session, the exact worktree) and says every git command runs as `git -C <that path> ...`.",
            "A session may also read, and only read, the directories the recipe steps come from when they lie outside the project (the ccpr data directory, `recipe_sources` entries) and, for a directory reached through a symlink, the link path as well as its target.",
            "The runner changes project state in one way only: when a session ends without a result it parks the item with the same engine call as `ccpr item ask` (question under `## Open Questions`, item back to `open`).",
            "It also writes a session binding, a log file and the session marker per session; all other writes come from the sessions it starts.",
            "It prints progress lines and a summary of done, parked and ended items, plus the reason if it stopped early (and the interrupted item, if any).",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| **Kill during `sprint start`** | Up to three steps in this order: the sprint in `sprints.yml` (a commit with `files`), the worktree `<project>.worktrees/<run id>` on the new branch `sprint/<name>`, then the run file commit on the base branch. A kill after the first leaves a sprint no run holds; a kill after the second leaves the worktree and branch without a recorded sprint; a kill before the first leaves `sprints.yml` modified. | Remove a leftover worktree (`git worktree remove --force <path>`) and its `sprint/<name>` branch (`git branch -D`), and run `sprint start` again; it creates the next sprint, one number is skipped (harmless). A modified `sprints.yml` is committed by the next sprint write. Remove an unwanted sprint from `sprints.yml` by hand before the next start; with the tracker provider delete it in the tracker. |",
        0,
        [
            "| **Kill during `sprint start`** | Up to three steps in this order: the sprint in `sprints.yml` (a commit with `files`), the worktree `<project>.worktrees/<run id>` on the new branch `sprint/<name>`, then the run file commit on the base branch.",
            "A kill after the first leaves a sprint no run holds; a kill after the second leaves the worktree and branch without a recorded sprint; a kill before the first leaves `sprints.yml` modified. | Remove a leftover worktree (`git worktree remove --force <path>`) and its `sprint/<name>` branch (`git branch -D`), and run `sprint start` again; it creates the next sprint, one number is skipped (harmless).",
            "A modified `sprints.yml` is committed by the next sprint write.",
            "Remove an unwanted sprint from `sprints.yml` by hand before the next start; with the tracker provider delete it in the tracker. |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "`abort` is an option of a gate decision only. It opens after the third failed",
        0,
        [
            "`abort` is an option of a gate decision only.",
            "It opens after the third failed gate attempt in a row (`retry`, `pass-with-conditions`, `abort`).",
            "A `repeat: per-sprint` phase opens a different decision after its gate passes (`next-iteration`, `phase-complete`, and `discard-sprint` while the run has a sprint).",
            "Deciding it merges the sprint branch into the base branch, or with `discard-sprint` throws the sprint away (below).",
            "To end a run that cannot go on, was started with the wrong recipe, or has a broken file, use `runs abandon`.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "`ccpr decide <id> next-iteration|phase-complete` for a sprint in its worktree",
        0,
        [
            "`ccpr decide <id> next-iteration|phase-complete` for a sprint in its worktree (`sprint_worktree`) refuses first, writing nothing, if the main checkout is not on the base branch (`sprint_base`), is dirty or in the middle of a git operation, or the sprint worktree is missing, has another branch checked out, has a merge in progress or has uncommitted changes; each message ends with what deciding merges.",
            "Otherwise it merges `sprint/<name>` into the base branch with `--no-ff` from the main checkout, which stays on the base branch, records the decision there, then removes the sprint worktree without `--force` and deletes the merged branch with `git branch -d`.",
            "A merge that conflicts is aborted, nothing is recorded, and the error names `ccpr runs land` (it merges the base branch into the sprint branch in the sprint worktree) and deciding again.",
            "If recording the decision fails after the merge, the merge stays, the command exits `1` and deciding again goes on from it.",
            "A worktree or branch that could not be removed is named in the output, with the command that removes it by hand; the merge and the decision stay.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "For a sprint that recorded its base (`sprint_base`) but no `sprint_worktree` (its branch is checked out in the main",
        0,
        [
            "For a sprint that recorded its base (`sprint_base`) but no `sprint_worktree` (its branch is checked out in the main checkout), `decide` refuses first, writing nothing, if the checkout is not on the sprint branch (on another branch or a detached HEAD; the message gives `git checkout sprint/<name>`, then decide again), is dirty (uncommitted agent memory under `.claude/agent-memory/` counts here, and the message names the files), git is busy, or the base branch is not merged into the sprint branch (`git merge --no-ff refs/heads/<base>`;",
            "`close-stories` does that, and the `sprint-branch` gate criterion fails until it is done).",
            "Merging the base into the sprint branch brings any change the base has made to `.ccpr-custom/` or `ccpr.config.yml` into the sprint, and the default `unchanged` gate criterion, which compares those paths with the phase start (only `.claude/rules/**` is excluded by the sprint phase's `may_change`), then reports them as changed.",
            "Otherwise it records the decision (a commit on the sprint branch), checks out the base and merges `sprint/<name>` into it with `--no-ff`; the sprint branch stays.",
            "If the checkout or the merge fails after the decision was recorded, the command exits `1` and says which branch is checked out and what to run by hand (`git checkout <base>`, `git merge --no-ff sprint/<name>`, after a `git merge --abort` if a merge is in progress); nothing is undone, and the decision stays recorded.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "`ccpr decide <id> discard-sprint` is the third option of the same decision and",
        0,
        [
            "`ccpr decide <id> discard-sprint` is the third option of the same decision and is offered only while the run has a sprint.",
            "For a sprint in its worktree it merges nothing: it records the decision on the base branch, starts the iteration again (the sprint's steps and its gate go with it) so you can start a new sprint, removes the sprint worktree without `--force` (one with uncommitted work stays and is named) and keeps `sprint/<name>`; deleting it is your step.",
            "With the `files` provider the finished items it lists are committed on the base branch and keep their state, so you reopen what should be built again; with `youtrack` they stay `done` in the tracker.",
            "For a sprint branch checked out in the main checkout it refuses on the same conditions as the merge above (wrong checkout, dirty checkout, busy git, missing base branch), writing nothing, except that the base branch need not be merged into the sprint branch: nothing is merged.",
            "Otherwise it records the decision in one commit on `sprint/<name>` and checks out the base branch.",
            "The base branch gets no commit, and `sprint/<name>` is kept; deleting it is your step.",
            "If the checkout fails after the record, the command exits `1` with the branch that is checked out and `git checkout <base>` to finish; nothing is undone.",
            "The run on the base branch is back in the sprint phase without a sprint, as before `sprint start`, so you can start a new sprint.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "For a sprint in its worktree the run file on the base branch records the sprint, so `ccpr decide <id> abort` of",
        0,
        [
            "For a sprint in its worktree the run file on the base branch records the sprint, so `ccpr decide <id> abort` of a three-failure gate decision and `ccpr runs abandon` close the run there as for any other run, and the sprint worktree is removed without `--force` like the worktree of a run (one with uncommitted work stays and is named);",
            "`sprint/<name>` is kept and deleting it is your step.",
            "What follows is the old layout, a sprint branch checked out in the main checkout.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "During such a sprint the run file on `sprint/<name>` records the sprint and its base",
        0,
        [
            "During such a sprint the run file on `sprint/<name>` records the sprint and its base branch; on the base branch it is still the copy from before the sprint, open and without a sprint.",
            "So a close on the sprint branch alone would leave the base branch showing the run open.",
            "`ccpr decide <id> abort` of a three-failure gate decision and `ccpr runs abandon`, taken on the sprint branch of the run, close it on both:",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "For a sprint branch checked out in the main checkout (the old layout) the close has two commits on the sprint branch and the base branch, and then the item reset (3.2.3).",
        0,
        [
            "For a sprint branch checked out in the main checkout (the old layout) the close has two commits on the sprint branch and the base branch, and then the item reset (3.2.3).",
            "If the checkout of the base branch or the second close fails after the first commit (or the process is killed between them), the run is closed on `sprint/<name>` and still open on the base branch, and the work item is not reset yet; nothing is undone.",
            "The error says what is done, which branch is checked out now and the way out: `git checkout <base>`, then `ccpr runs abandon <run> --reason <why>` on the base branch, which also resets the item.",
            "If the base branch's copy is already closed, run `ccpr item set <id> --state open` instead (only if the item is still `in-progress`).",
            "If the base branch's copy does not load, the error says so and names three steps: `git checkout <base>`, `ccpr runs abandon <run> --reason <why>` (it removes the broken copy but does not reset the item), then `ccpr item set <id> --state open` (only if the item is still `in-progress`).",
            "A tracker error of the reset (with the `files` provider also a failed commit of the item state) comes after both closes; the error says the run is closed on both branches and the base branch is checked out, and names `ccpr item set <id> --state open`.",
            "The close commit on the base branch carries `mirror: open`, although the reset runs only afterwards, so the repair in section 2.4 shows it after a kill between the two.",
            "If the base branch's copy is closed or missing, the only close commit, the one on `sprint/<name>`, carries `mirror: open` instead; otherwise the sprint-branch commit carries no `mirror:` line.",
            "If git fails while reading the base branch's copy, the error is raised before anything is written.",
            "A run without a work item records none.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "| start | yes | you answer questions, confirm dependencies, set items `ready`; the sprint and its worktree are created |",
        0,
        [
            "| start | yes | you answer questions, confirm dependencies, set items `ready`; the sprint and its worktree are created |",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "| close-stories | yes | the base branch is landed in the sprint branch; you see what is done and what is parked |",
        0,
        [
            "| close-stories | yes | the base branch is landed in the sprint branch; you see what is done and what is parked |",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "`ccpr sprint start` creates the sprint and, next to the project, the sprint",
        0,
        [
            "`ccpr sprint start` creates the sprint and, next to the project, the sprint worktree `<project>.worktrees/<run id>` on a new branch `sprint/<sprint name>` (whitespace becomes `-`), started from the branch that is checked out, and runs `commands.setup` in it.",
            "The main checkout stays on that branch, the base branch, and has to be clean before: the orchestrator commits the sprint document first.",
            "The base branch is recorded in the run (`sprint_base`).",
            "From here on the merged items land on the sprint branch in the sprint worktree, while the engine's commits and the sprint document stay on the base branch.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "Then the orchestrator tells you to start the runner (or, if you work",
        0,
        [
            "Then the orchestrator tells you to start the runner (or, if you work interactively, that the sprint worktree now belongs to the build).",
            "Nobody should work in the main checkout or in the sprint worktree during the build.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "The main checkout stays on the base branch, and the orchestrator runs every `ccpr` command there.",
        0,
        [
            "The main checkout stays on the base branch, and the orchestrator runs every `ccpr` command there.",
            "Code is built in a linked worktree on the branch `item/<id>`, which starts from the sprint branch, and is merged into the sprint branch in the sprint worktree: [item worktrees](../storage.md#d-item-worktrees).",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "**Check.** The main checkout and the sprint worktree are clean (agent memory excepted) and no merge",
        0,
        [
            "**Check.** The main checkout and the sprint worktree are clean (agent memory excepted) and no merge or rebase runs, otherwise the whole step stops for you.",
            "A leftover from a dead session (an item still `in-progress` or `resolved`) is never resumed or accepted: it is parked with a question that says whether its branch is merged.",
            "When the runner gives a session one item, the runner does this parking itself.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "**Take it.** The item becomes `in-progress`. `ccpr sprint worktree`",
        0,
        [
            "**Take it.** The item becomes `in-progress`.",
            "`ccpr sprint worktree` creates the worktree fresh, or reuses the branch of a parked item and rebases it onto the sprint branch, and runs `commands.setup` in it.",
            "A dirty or inconsistent worktree, a rebase conflict or a failing setup becomes a question.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "**Review.** `code-reviewer` reads the diff against the sprint branch.",
        0,
        [
            "**Review.** `code-reviewer` reads the diff against the sprint branch.",
            "The developer fixes every critical and important finding.",
            "At most three review rounds in total per item, then a question.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "Accepted: the orchestrator checks that the branch does not touch",
        0,
        [
            "Accepted: the orchestrator checks that the branch does not touch protected paths (see [protection](../storage.md#protection)).",
            "If it does, nothing is merged and a question is asked.",
            "Otherwise the branch is merged into the sprint branch in the sprint worktree with `git merge --no-ff` (message `<type>: <title> (<id>)`), then `item accept`, then the item's worktree and branch are removed.",
            "A merge conflict is aborted and becomes a question.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "**Record.** The result goes into `## Implementation` and `## Review` of",
        0,
        [
            "**Record.** The result goes into `## Implementation` and `## Review` of the sprint document and is committed on the base branch.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "`ccpr sprint run` is human-only. Start it in a terminal after the start step,",
        0,
        [
            "`ccpr sprint run` is human-only.",
            "Start it in a terminal after the start step, outside any Claude Code session, and leave the main checkout and the sprint worktree alone while it runs.",
            "It works only while the run's current step is the `build` step, the only step that declares itself unattended.",
            "Flags, exit codes, preconditions and logs: [commands](../commands.md#ccpr-sprint-run).",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "The step starts with a landing, before the groups above are shown: the orchestrator runs `ccpr runs land`, which merges",
        0,
        [
            "The step starts with a landing, before the groups above are shown: the orchestrator runs `ccpr runs land`, which merges the base branch into the sprint branch in the sprint worktree when the base changed in code; on a conflict it stops and asks you.",
            "The gate's `sprint-branch` criterion fails until this is done, so the gate and the holistic review see the sprint as it will land on the base.",
            "What the phase itself commits on the base branch does not count as the base having moved; a code change there after this step fails the criterion again, and the way out is `ccpr runs land` again and a new holistic review.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "After a passed gate you choose `next-iteration` (another sprint, back to",
        0,
        [
            "After a passed gate you choose `next-iteration` (another sprint, back to plan) or `phase-complete`.",
            "Either way `ccpr decide` merges the sprint branch into the base branch from the main checkout (`--no-ff`, no checkout is switched), records your decision there, then removes the sprint worktree and deletes the merged branch: the base branch gets the whole sprint only now, with your decision as the approval.",
            "It refuses before writing anything while the main checkout is dirty or not on the base branch, or the sprint worktree is missing, on another branch or not clean.",
            "A failure after the merge never undoes it, and what stays is named.",
            "The next sprint's plan picks up the returned items, and its worktree is made at the same path.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "`discard-sprint` merges nothing: it records your decision on the base branch, starts the iteration again, removes",
        0,
        [
            "`discard-sprint` merges nothing: it records your decision on the base branch, starts the iteration again, removes the sprint worktree and keeps `sprint/<name>`; deleting the sprint branch is up to you.",
            "It lists the sprint's items that already read `done`.",
            "With the `youtrack` provider they stay `done` in the tracker and you clean them up; with the `files` provider they are committed on the base branch and keep their state, so you reopen what should be built again.",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "`abort` of a three-failure decision and `ccpr runs abandon` close the run on the base branch as always and",
        0,
        [
            "`abort` of a three-failure decision and `ccpr runs abandon` close the run on the base branch as always and remove the sprint worktree without force (one with uncommitted work stays and is named); the sprint branch is kept.",
            "See [ending a run](../ending-a-run.md).",
        ],
    ),
    (
        "docs/handbook/recipes/software-project.md",
        "A run that started its sprint before the sprint moved into its own worktree finishes the old way: its sprint",
        0,
        [
            "A run that started its sprint before the sprint moved into its own worktree finishes the old way: its sprint branch is checked out in the main checkout, `close-stories` merges the base branch there, and `decide`, `abort` and `abandon` check out the base branch from the sprint branch.",
            "Its next sprint starts in a worktree.",
            "See [ending a run](../ending-a-run.md).",
        ],
    ),
    (
        "docs/handbook/storage.md",
        "| `.ccpr-state/runs/<recipe>-<4 hex>.md` | One file per run. The frontmatter is the state (phase, iteration, steps done, decisions, last gate verdict, work item, sprint, `sprint_base` (the branch the sprint branch was created from) and `sprint_worktree` (present only while the sprint lives in its worktree), base commits, `ccpr_version`). The body is empty at start; the engine carries it over unchanged. | The engine only |",
        0,
        [
            "| `.ccpr-state/runs/<recipe>-<4 hex>.md` | One file per run.",
            "The frontmatter is the state (phase, iteration, steps done, decisions, last gate verdict, work item, sprint, `sprint_base` (the branch the sprint branch was created from) and `sprint_worktree` (present only while the sprint lives in its worktree), base commits, `ccpr_version`).",
            "The body is empty at start; the engine carries it over unchanged. | The engine only |",
        ],
    ),
    (
        "docs/handbook/storage.md",
        "| `.ccpr-state/sprints.yml` | Known sprints (`<KEY> Sprint <N>`). `files` provider only. Committed on the base branch, which stays checked out in the main checkout during a sprint, like the run file and every other state commit. | `ccpr sprint start` |",
        0,
        [
            "| `.ccpr-state/sprints.yml` | Known sprints (`<KEY> Sprint <N>`).",
            "`files` provider only.",
            "Committed on the base branch, which stays checked out in the main checkout during a sprint, like the run file and every other state commit. | `ccpr sprint start` |",
        ],
    ),
    (
        "docs/handbook/storage.md",
        "The sprint branch itself lives in the sprint worktree `<project folder>.worktrees/<run id>`, which `ccpr sprint start` creates next to the project (the same sibling directory) and `ccpr decide` removes after it merged the sprint branch into the base branch; the main checkout stays on the base branch.",
        0,
        [
            "The sprint branch itself lives in the sprint worktree `<project folder>.worktrees/<run id>`, which `ccpr sprint start` creates next to the project (the same sibling directory) and `ccpr decide` removes after it merged the sprint branch into the base branch; the main checkout stays on the base branch.",
        ],
    ),
    (
        "docs/handbook/storage.md",
        "The sprint build works on each item in its own linked git worktree on branch",
        0,
        [
            "The sprint build works on each item in its own linked git worktree on branch `item/<id>`, at `../<project folder>.worktrees/<id>`: a sibling of the project folder, so nothing needs a `.gitignore` entry.",
            "`ccpr sprint worktree <id>` creates it, on a new branch `item/<id>` from the sprint branch `sprint/<sprint name>` of the run (dependent items see their predecessors' code), and runs `commands.setup` in it. git does not copy ignored files such as a `.venv` into a worktree, so `commands.setup` is what gives it its environment; see [`sprint worktree`](commands.md#ccpr-sprint-worktree).",
            "After a merge into the sprint branch the main session removes the worktree and deletes the branch; branch and worktree of a parked item stay for the next sprint.",
            "Git keeps worktree metadata under `<git common dir>/worktrees/`.",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/manifest.md",
        "the report's base_commit field is the start of this run's review range",
        0,
        [
            "the report's base_commit field is the start of this run's review range (see \"Determining the range\" below: this run's iteration_base, or for a sprint in its worktree the output of `git merge-base <base> <head>` for the `review_range` of `ccpr status --json`), so the review actually covers the whole promised range, not just the latest commit, and its verdict holds: no unresolved Critical findings",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/manifest.md",
        "no baseline rule (B<n>) and no Must rule of",
        0,
        [
            'no baseline rule (B<n>) and no Must rule of .claude/rules/constitution.md is broken by the diff or by a commit message of the review range (see "Determining the range" below; a rule about commits is otherwise unchecked); a project with no such file is checked against the baseline rules only',
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/manifest.md",
        "A whole-iteration review, meant to be dropped into any recipe at the",
        0,
        [
            "A whole-iteration review, meant to be dropped into any recipe at the end of a sprint iteration or before a release -- scope is never one commit or one file list, it's everything the current phase/iteration accumulated: from `RunState.iteration_base` (the commit recorded when the phase/iteration began: when the run starts, and again each time it enters a new phase or iteration) to the project's current `HEAD`, or for a sprint in its worktree the review range described under \"Determining the range\".",
            "Per-step reviews already happened along the way; this catches what only shows up across the whole range -- a fix in commit 3 that a later commit's refactor quietly undoes, a cross-cutting concern no single diff made obvious.",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/manifest.md",
        "`ccpr status --json` says which range applies. For a sprint in its worktree",
        0,
        [
            "`ccpr status --json` says which range applies.",
            "For a sprint in its worktree (`sprint_worktree` is present, `p5-sprint` between `ccpr sprint start` and `ccpr decide`) the range is its `review_range`: the commits `<base>..<head>` and the diff `<base>...<head>`, with `base` the branch checked out in the main checkout and `head` the sprint branch `sprint/<name>`.",
            "A base that `close-stories` landed in the sprint branch does not reach it: what the base branch brought in is not the sprint's own.",
            "`base_commit` of the report is the output of `git merge-base <base> <head>` and `reviewed_head` the full sha of `head`.",
            "Without `sprint_worktree` (a phase that has no sprint branch, such as `p6-qa`, and a sprint started before the sprint moved into its own worktree) the range is `iteration_base..HEAD`, `base_commit` is `iteration_base` and `reviewed_head` is `HEAD`.",
            "The `fresh_head` criterion compares `reviewed_head` with the same `head`: the tip of the sprint branch while the sprint worktree exists, `HEAD` otherwise.",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/manifest.md",
        "`team` is `[code-reviewer]` -- the same role that writes the report --",
        0,
        [
            "`team` is `[code-reviewer]` -- the same role that writes the report -- so `gate_by` can't be `code-reviewer` (a phase's judge must not also be a member of its own team).",
            "Rather than pick an unrelated agent as `gate_by` just to have one, this phase's only criterion that actually needs a judgement call (exit[1]) names its own judge directly: a *fresh* `review` criterion (`fresh: true`) run by `code-reviewer` again, in a new session with no memory of writing the report.",
            "`fresh: true` is what makes this legal despite `code-reviewer` being on the team (the recipe check and `ccpr gate` both accept a `fresh: true` review judge who is on the team) -- the point isn't a different *role*, it's a different *instance*, reading the committed report the same way anyone else would rather than trusting its own earlier judgement.",
            'The report existing, being current (its `reviewed_head` matching the tip of the range, see "Determining the range") and covering the required section headings is machine-checked by exit[0], so no `gate_by` fallback is needed either.',
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/manifest.md",
        "`fresh_head` (exit[0]) only proves the report is *current* -- that its",
        0,
        [
            "`fresh_head` (exit[0]) only proves the report is *current* -- that its `reviewed_head` matches the tip of the range (`HEAD`, or the sprint branch) right now.",
            'It says nothing about *range*: a report that reviewed only the latest commit, stamped with the correct `reviewed_head`, passes exit[0] exactly as well as one that genuinely covered the whole range (see "Determining the range") this phase exists to catch.',
            "`ccpr gate`'s `fresh_head` check is deliberately kept generic (any artifact criterion can use it, with no assumption a `RunState.iteration_base` is even relevant to what it is checking) rather than special-cased into also validating a `base_commit` field -- so exit[1]'s fresh reviewer checks that explicitly instead: `base_commit` must be the start of this run's range (`iteration_base`, or the fork point `git merge-base <base> <head>` for a sprint in its worktree).",
            "A judged check can't be gamed by a report claiming a range it didn't actually cover any more than a machine one that only looks at the field's presence could -- verifying the field's *value* still needs a reader who can tell whether the report's actual content matches what it claims.",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/review.md",
        "Run `ccpr status --json` for this run's `run`, `phase`, `iteration`",
        0,
        [
            "Run `ccpr status --json` for this run's `run`, `phase`, `iteration` and `iteration_base`.",
            "If it has `sprint_worktree`, the range is its `review_range`: `base` and `head` are read from there; if `review_range` is `null`, stop, do not brief `code-reviewer`, and tell the human the `review_range_error` (the reason and the way out).",
            "Without `sprint_worktree` the range is `iteration_base..HEAD`, so `base` is `iteration_base` and `head` is `HEAD`.",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/review.md",
        "Capture the sha of `head` once (`git rev-parse <head>`)",
        0,
        [
            "Capture the sha of `head` once (`git rev-parse <head>`) and produce `git diff <base>...<that sha>` (or the equivalent changed-file list for a very large diff).",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/review.md",
        "Also produce the commit messages of the range:",
        0,
        [
            "Also produce the commit messages of the range: `git log --format='%h %B' <base>..<that sha>` (the reviewer has no shell).",
            'Say explicitly "no constitution file" if `.claude/rules/constitution.md` does not exist, otherwise hand over its `## Must` rules inline (the reviewer has no shell and must not guess).',
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/review.md",
        "If `head` moved since step 2 (a concurrent change landed), recompute",
        0,
        [
            "If `head` moved since step 2 (a concurrent change landed), recompute the diff against the new `head` and re-run this step -- a report reviewing a commit that's no longer `head` stops satisfying the phase's `fresh_head` exit criterion once files outside `.ccpr-state/` changed since.",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/review.md",
        "`base_commit`: the `iteration_base` from step 1 or, for a sprint in its worktree, the output of",
        0,
        [
            "`base_commit`: the `iteration_base` from step 1 or, for a sprint in its worktree, the output of `git merge-base <base> <head>`",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/review.md",
        "`reviewed_head`: the full sha of `head` from step 2",
        0,
        [
            "`reviewed_head`: the full sha of `head` from step 2",
        ],
    ),
    (
        "src/ccpr/data/phases/holistic-review/review.md",
        "This step produces the report; it does not judge it. The phase's",
        0,
        [
            "This step produces the report; it does not judge it.",
            "The phase's the phase's verdict criterion (`review`, `fresh: true`) is a separate, later invocation of `code-reviewer` at gate time, briefed with its own `check` text -- verify the written report's `base_commit` field is the start of the range (`iteration_base`, or the fork point of the sprint branch from `base`) and its verdict still holds, not a re-run of this step's prompt.",
            'The same goes for the phase\'s constitution criterion: brief that fresh judge with the diff and the `git log` messages of the range (`<base>..<head>`, read fresh), and say explicitly "no constitution file" or hand over the Must rules inline; it has no shell and must not guess which of the two is the case.',
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "Build the items of the sprint, one after the other, until none is pickable.",
        0,
        [
            "Build the items of the sprint, one after the other, until none is pickable.",
            "If a human is working with you, tell them first: from here the sprint worktree is the build's; they should not work in it meanwhile.",
            "Performed by the orchestrator (the main session): it takes an item, has the roles build, review and judge it, and moves the item through its states.",
            "A decision nobody recorded, a denied command, anything unclear: ask in the ticket and stop with this item.",
            "Never guess.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "The engine commits its own state (the run file, the item files of the `files`",
        0,
        [
            "The engine commits its own state (the run file, the item files of the `files` provider) on whatever branch the main checkout has.",
            "So the **main checkout stays on its base branch (`sprint_base` in `ccpr runs --json`, usually `main`), and every `ccpr` command is run there, by you, the orchestrator**.",
            "The sprint branch `sprint/<name>` lives in the sprint worktree, `../<project-folder>.worktrees/<run-id>` (`ccpr status --json` names it as `sprint_worktree`).",
            "Code is built in a linked worktree on its own branch, `item/<id>`, which starts from the sprint branch, and is merged into the sprint branch in the sprint worktree, never into the base branch: the base branch receives the whole sprint only when `ccpr decide` merges it.",
            "The sprint document `.ccpr-docs/project/sprint.md` and every state commit stay on the base branch.",
            "The item worktree holds a copy of `.ccpr-state/` that is stale and must never be used; nobody stages or commits anything under `.ccpr-state/`, `.claude/`, `.ccpr-custom/` or `ccpr.config.yml`.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "A sprint that was started before the sprint moved into its own worktree has no",
        0,
        [
            "A sprint that was started before the sprint moved into its own worktree has no `sprint_worktree` in `ccpr status --json`: its sprint branch is checked out in the main checkout, and `<sprint worktree>` below is the main checkout too, so every `git -C <sprint worktree>` is `git -C <project root>`.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "**Every git command names its directory.** The sprint runner's prompt names",
        0,
        [
            "**Every git command names its directory.** The sprint runner's prompt names the absolute paths `<project root>` (the main checkout), `<sprint worktree>` and `<worktree>` (the item's worktree), and the runner allows git only in the form `git -C <project root> ...`, `git -C <sprint worktree> ...` and `git -C <worktree> ...`.",
            "So every git command in the main checkout runs as `git -C <project root> ...`, every one in the sprint worktree as `git -C <sprint worktree> ...`, every one in the item's worktree as `git -C <worktree> ...`, and none as a bare `git ...`: a bare command follows the session's working directory, which step 6's `cd` moves into the worktree.",
            "Without the runner, `<project root>` is the path of the main checkout.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "The main checkout must be on its base branch, clean, with no git",
        0,
        [
            "The main checkout must be on its base branch, clean, with no git operation in progress: `git -C <project root> branch --show-current` names the base branch (`sprint_base`), and `git -C <project root> status` shows no changes (apart from `.claude/agent-memory/`, which the agents write during every session;",
            "`close-stories` commits it) and no merge, rebase, cherry-pick or revert in progress.",
            "The sprint worktree must be clean on the sprint branch, with no git operation in progress either: `git -C <sprint worktree> branch --show-current` names `sprint/<name>` (note it as the sprint branch) and `git -C <sprint worktree> status` shows no changes (apart from `.claude/agent-memory/`, which the agents write during every session) and no merge, rebase, cherry-pick or revert in progress.",
            "If any of that is not so, stop the whole step and report it to the human.",
            "Never repair it yourself.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "Leftovers of a session that died (only without an item id: with one, exactly",
        0,
        [
            'Leftovers of a session that died (only without an item id: with one, exactly that item wins and the sprint runner itself parks an item whose session ended without a result): run `ccpr item list --sprint "<name>"`.',
            "Any item of the sprint in `in-progress` or `resolved` that this session did not start is such a leftover.",
            'Never resume it and never accept it: `ccpr item ask <id> "previous session ended in state <state>; branch item/<id> is <merged into the sprint branch | not merged>; needs a human"` (`git -C <sprint worktree> branch --merged` also lists a fresh branch with no commits of its own; a branch counts as merged only if `git -C <sprint worktree> log --merges --grep "(<id>)" --oneline` finds its merge commit).',
            "The item goes back to `open`, parked;",
            "`close-stories` names it for the human.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "Prepare the worktree for `<worktree>` = `../<project-folder>.worktrees/<id>`",
        0,
        [
            "Prepare the worktree for `<worktree>` = `../<project-folder>.worktrees/<id>` with `ccpr sprint worktree <id> --json`.",
            "It creates the worktree on branch `item/<id>` starting from the sprint branch, or brings an existing one up to date (a rebase onto the sprint branch), and runs `commands.setup` of `ccpr.config.yml` in it.",
            "With several open runs and no bound session, `ccpr sprint worktree` needs `--run <run id>` and exits `2` without it.",
            "Exit `0`: the worktree is ready at the `worktree` field.",
            "When `rebased` is true, record the new hashes from `commits`: a rebase rewrites the hashes of the commits an earlier sprint recorded.",
            "Exit `1`: ask (step 8) with the message the command printed and stop with this item.",
            "A refusal that names the main checkout (a detached HEAD, an `item/*` branch checked out there) or the sprint branch stops the whole step, not only this item.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "Review loop. Keep one review-round counter per item, at most 3 rounds.",
        0,
        [
            "Review loop.",
            "Keep one review-round counter per item, at most 3 rounds.",
            "Brief `code-reviewer` with the output of `git -C <sprint worktree> diff refs/heads/<sprint-branch>...refs/heads/item/<id>` and the commit list `git -C <sprint worktree> log refs/heads/<sprint-branch>..refs/heads/item/<id>` (it has no shell).",
            "Have `senior-developer` fix every Critical and Important finding with tests and commits of their own, then review again (the next round).",
            "A fix for red tests belongs to the current round.",
            "Brief every fix (a review round, red tests, a rejection) with step 4's git form (`git -C <worktree> status`, never `cd <worktree> && git status`) and its commit rule.",
            "Findings still unresolved after round 3, or tests still red after round 3: ask with what is open (step 8) and stop with this item.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "Accepted: first the protected-path check: `git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>`",
        0,
        [
            "Accepted: first the protected-path check: `git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>` must list nothing under `.ccpr-state/`, `.claude/` or `.ccpr-custom/` (`.claude/agent-memory/` is no protected path: the agents write it), and not `ccpr.config.yml`.",
            "If it does, do not merge: ask (step 8) and stop with this item; a human decides.",
            'Phrase the question as "the branch touches protected paths; see `git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>`".',
            'Then, in the sprint worktree run `git -C <sprint worktree> merge --no-ff -m "<conventional type>: <item title> (<id>)" refs/heads/item/<id>` (a merge commit with a message, so no editor opens; do not assume fast-forward).',
            'On a conflict run `git -C <sprint worktree> merge --abort`, ask "merge conflict ..." naming the files (step 8) and stop with this item.',
            "After a clean merge run `ccpr item accept <id>`; if that command fails, stop the whole step and report it (the branch is merged but the item is still `resolved`: `close-stories` names it).",
            "Then `git -C <project root> worktree remove --force <worktree>` (build output may be left in it) and `git -C <sprint worktree> branch -d item/<id>`.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/build.md",
        "Record the item in `.ccpr-docs/project/sprint.md`, whatever happened to it,",
        0,
        [
            "Record the item in `.ccpr-docs/project/sprint.md`, whatever happened to it, including an item that stopped at any step.",
            "In `## Implementation` add one entry: the id, done or parked and why, the commits (hash and subject;",
            '"no commits" if there are none), the test that shows each acceptance criterion, and the result of the last full test run (or "not run").',
            'In `## Review` add: the review rounds and their findings, the `qa-tester` verdict and any rejections (or "not reached").',
            "Create a section the first time it is needed.",
            'Then commit `.ccpr-docs/project/sprint.md` on the base branch by explicit path (`git -C <project root> add .ccpr-docs/project/sprint.md`, then `git -C <project root> commit -m "docs: sprint record for <id>" -- .ccpr-docs/project/sprint.md`).',
            "The sprint list and the tracker state files are committed by the engine itself; do not commit them.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/close-stories.md",
        "First land the base branch in the sprint branch, while the sprint worktree is clean. The base",
        0,
        [
            "First land the base branch in the sprint branch, while the sprint worktree is clean.",
            "The base branch is `sprint_base` in this run's entry of `ccpr runs --json`.",
            "Run `ccpr runs land`: when the base branch changed in code since the sprint branch last had it, it merges the base branch into `sprint/<n>` in the sprint worktree (nothing to commit if it did not).",
            "On a conflict it leaves the merge open there and exits `1`: stop and ask the human; do not resolve it alone and do not go on to the next step.",
            "The gate's `sprint-branch` criterion fails until the sprint branch has what the base branch changed in code, so the gate covers `<base>..sprint/<n>`, and `ccpr decide` can then merge the sprint into the base without a conflict.",
            "What this phase commits on the base branch itself (the sprint document, the retro, the holistic report, the agent memory and what `may_change`) does not count; a code change on the base branch after this step fails the criterion again, and the way out is `ccpr runs land` again and a new holistic review.",
            "A sprint without `sprint_worktree` in `ccpr status --json` (started before the sprint moved into its own worktree) has its branch checked out in the main checkout: run `git merge --no-ff refs/heads/<base>` there instead.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/close-stories.md",
        "For every item that is not `done`, check whether its work already landed:",
        0,
        [
            'For every item that is not `done`, check whether its work already landed: `git -C <sprint worktree> branch --merged` lists `item/<id>` if it is reachable from the sprint branch (for a sprint without `sprint_worktree` the sprint worktree is the main checkout), but a fresh branch with no commits of its own is listed too: it is merged only if `git -C <sprint worktree> log --merges --grep "(<id>)" --oneline` finds its merge commit.',
            'A merged branch on an item that is `open`, `in-progress` or `resolved` means a session merged it but died (or was stopped) before `ccpr item accept`; a runner\'s park text says so too ("branch item/<id> is merged into ...").',
            "Tell the human; if they decide the work is accepted, run `ccpr item set <id> --state resolved` (skip it if the item is already `resolved`) and then `ccpr item accept <id>`.",
            "Without their word, leave it.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "the report's base_commit field is the start of the sprint's review",
        0,
        [
            "the report's base_commit field is the start of the sprint's review range (see \"The sprint's review range\" below: `git merge-base <base> <head>` of the `review_range` of `ccpr status --json` for a sprint in its worktree, else this run's iteration_base), so the review actually covers the whole promised range, not just the latest commit, and its verdict holds: no unresolved Critical findings",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "no baseline rule (B<n>) and no Must rule of",
        0,
        [
            "no baseline rule (B<n>) and no Must rule of .claude/rules/constitution.md is broken by the diff or by a commit message of the sprint's review range (see \"The sprint's review range\" below; a rule about commits is otherwise unchecked); a project with no such file is checked against the baseline rules only",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        'P5 of a software project: "build the next slice." One iteration of this',
        0,
        [
            'P5 of a software project: "build the next slice." One iteration of this phase is one sprint; the recipe entry has `repeat: per-sprint`, so it is a single entry that runs once per sprint.',
            "When the gate passes, the engine opens a decision: `next-iteration` starts another sprint, `phase-complete` moves on, `discard-sprint` throws the sprint away.",
            "Only the human decides that.",
            "The first two also merge the sprint into the branch it started from;",
            '`discard-sprint` merges nothing (see "The sprint worktree").',
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`start` (orchestrator) shows the proposal and, with the human, answers the",
        0,
        [
            "`start` (orchestrator) shows the proposal and, with the human, answers the questions in the tickets, sets the dependencies, and sets the items the human confirmed to `ready` (Definition of Ready: the human confirmed that nothing is undecided).",
            'Then, from a clean checkout, `ccpr sprint start` (it creates the sprint worktree on the sprint branch, see "The sprint worktree"), `ccpr item set <id> --sprint <name>` for each confirmed item, and the resulting listing into `## Items`.',
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`build` (orchestrator, **`unattended: true`**) takes the pickable items",
        0,
        [
            "`build` (orchestrator, **`unattended: true`**) takes the pickable items one after the other (`ccpr sprint next-item`: in the sprint, `ready`, every dependency `done`).",
            "Per item: `senior-developer` builds it test-first in a linked worktree on branch `item/<id>` that starts from the sprint branch, `code-reviewer` reviews `<sprint branch>..item/<id>` (at most three rounds), the full tests run, the item is `resolved`, `qa-tester` judges it against its acceptance criteria, and an accepted item is merged into the sprint branch in the sprint worktree (never into the base branch) and set `done` (`item accept`).",
            "Anything undecided becomes a question in the ticket (`item ask`) and the item goes back to `open`.",
            "The orchestrator records each item in `## Implementation` and `## Review`.",
            "The step ends when nothing is pickable.",
            "The flag `unattended` only says the step needs no human while it runs; the sprint runner refuses a step that does not declare it.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`close-stories` (orchestrator) first lands the base branch in the sprint",
        0,
        [
            "`close-stories` (orchestrator) first lands the base branch in the sprint branch with `ccpr runs land` (a conflict goes to the human), then shows the human what is `done`, what is parked (open with questions) and anything else; every item that is not `done` leaves the sprint (`--clear-sprint`, state kept) and goes back into the backlog.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`retro/reflect` and `holistic-review/review` are the shared steps",
        0,
        [
            "`retro/reflect` and `holistic-review/review` are the shared steps of the `retro` and `holistic-review` phases: the reflection on this sprint, then a whole-sprint review over the sprint's review range (see \"The sprint's review range\").",
            "The holistic review is last on purpose: it must see the final state, and the retro's instinct commits (they touch files outside `.ccpr-state/`) land before it.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`ccpr sprint start` creates the worktree `../<project-folder>.worktrees/<run id>` on a new branch",
        0,
        [
            "`ccpr sprint start` creates the worktree `../<project-folder>.worktrees/<run id>` on a new branch `sprint/<sprint name>` (whitespace in the name becomes `-`), started from the branch that is checked out, runs `commands.setup` in it and records `sprint_worktree` in the run file, next to the branch it started from (`sprint_base`).",
            "The main checkout stays on the base branch.",
            "It refuses a dirty checkout, a detached HEAD, a git operation in progress, a checkout that is already on a `sprint/*` or `item/*` branch and a run that builds in a worktree of its own; if the worktree cannot be made or recorded after the sprint was created, it removes what it made and names the way out.",
            "Code lands on the sprint branch only: the item branches start from it and are merged into it in the sprint worktree.",
            "The engine's state (the run file, the items of the `files` provider, the sprint list), the sprint document, the retro and the holistic report are committed on the base branch in the main checkout.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`close-stories` runs `ccpr runs land`, which merges the base branch into the sprint branch in the sprint",
        0,
        [
            "`close-stories` runs `ccpr runs land`, which merges the base branch into the sprint branch in the sprint worktree when the base changed in code since the sprint branch last had it.",
            "The last exit criterion (`sprint-branch`) fails until the sprint worktree is on the sprint branch with no merge in progress and nothing uncommitted, and the sprint branch has what the base branch changed in code.",
            "What the phase itself commits on the base branch does not count as a change of the base: the documents it declares as `outputs`, what it may change (`may_change`) and the agents' memory.",
            "Any other change on the base branch after `close-stories` fails the criterion again; the way out is `ccpr runs land` and a new holistic review.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "The human's `ccpr decide` (`next-iteration` or `phase-complete`) merges `sprint/<n>` into the base branch with",
        0,
        [
            "The human's `ccpr decide` (`next-iteration` or `phase-complete`) merges `sprint/<n>` into the base branch with `--no-ff` from the main checkout, which stays on the base branch, records the decision there, then removes the sprint worktree without `--force` and deletes the merged branch (`git branch -d`).",
            "A failure after the merge never undoes it, and a worktree or branch that stays is named in the output.",
            "`decide` refuses first, with nothing written, while the main checkout is not on the base branch, is dirty or is in the middle of a git operation, or the sprint worktree is missing, has another branch checked out, has a merge in progress or has uncommitted changes.",
            "The next `ccpr sprint start` makes a new worktree at the same path.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`discard-sprint` is the third option of that decision. It records the decision on the base branch, starts the",
        0,
        [
            "`discard-sprint` is the third option of that decision.",
            "It records the decision on the base branch, starts the iteration again (its steps and its gate go with the sprint), removes the sprint worktree without `--force` (one with uncommitted work stays and is named) and keeps `sprint/<n>` (deleting it is the human's step); nothing is merged.",
            "Its output lists the sprint's items already `done` in the tracker, which stay as they are: with the `files` provider they are committed on the base branch, with `youtrack` they are in the tracker.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "`abort` of a three-failure gate decision and `ccpr runs abandon` close the run on the base",
        0,
        [
            "`abort` of a three-failure gate decision and `ccpr runs abandon` close the run on the base branch as always and remove the sprint worktree the same way;",
            "`sprint/<n>` is kept.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "A run that started its sprint before the sprint moved into its own worktree (its run file has a `sprint` and no",
        0,
        [
            'A run that started its sprint before the sprint moved into its own worktree (its run file has a `sprint` and no `sprint_worktree`) finishes the old way: its sprint branch stays checked out in the main checkout, `close-stories` merges the base branch with `git merge --no-ff refs/heads/<base>`, the `sprint-branch` criterion asks for that checkout to be on the sprint branch with `sprint_base` merged in, and `decide`, `abort` and `ccpr runs abandon` leave the sprint branch for the base branch as the handbook\'s "Ending a run" describes.',
            "A writing command is not refused on that checkout while such a run is open.",
            "The next sprint of that run starts in a worktree.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "For a sprint in its worktree (`ccpr status --json` has `sprint_worktree`) the review reads the `review_range`",
        0,
        [
            "For a sprint in its worktree (`ccpr status --json` has `sprint_worktree`) the review reads the `review_range` of `ccpr status --json`: the commits `<base>..<head>` and the diff `<base>...<head>`, with `base` the branch checked out in the main checkout and `head` the sprint branch `sprint/<n>`.",
            "What the base branch brought in, a base that `close-stories` landed in the sprint branch included, is not in it.",
            "`base_commit` of the report is the output of `git merge-base <base> <head>`, and `reviewed_head` is the full sha of `head`.",
            "For a sprint without `sprint_worktree` the range is `iteration_base..HEAD` as before.",
            "The report's `fresh_head` criterion compares `reviewed_head` with the tip of the sprint branch while the sprint worktree exists, with `HEAD` otherwise.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "The code is committed per item, in its worktree branch; `build` merges an",
        0,
        [
            "The code is committed per item, in its worktree branch;",
            "`build` merges an accepted item into the sprint branch in the sprint worktree and commits the sprint document on the base branch in the main checkout after each item.",
            "`ccpr step done` of `close-stories` commits the last of it on the base branch, before the retro.",
            "The engine commits its state (`.ccpr-state/`: the sprint list, the tracker state, the run file) itself, at every write; never commit it by hand.",
            "The retro's instincts and its report are committed on the base branch before the holistic review too (the step commits each instinct on its own, `ccpr step done reflect` then commits the report).",
            "The holistic report is only valid while nothing but engine state (`.ccpr-state/`) and the report itself changed on the sprint branch since its `reviewed_head` (`fresh_head`, which compares with the sprint branch, so what the phase commits on the base branch does not make it stale).",
            "So commit no code on the sprint branch after the holistic review.",
            "The report itself is committed on the base branch by the gate pass, which commits the phase's declared documents after `fresh_head` was checked; that does not make it stale.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "The gate's `code-reviewer` criterion fails. Go back: `senior-developer`",
        0,
        [
            "The gate's `code-reviewer` criterion fails.",
            "Go back: `senior-developer` fixes the findings in follow-up commits in the sprint worktree (the staging rule of `build`: explicit paths, never `.ccpr-state/`), the orchestrator updates `## Implementation` and `## Review` and commits them on the base branch, then re-run `holistic-review/review` for a new report at the new tip of the sprint branch (the report file is overwritten) and retry the gate.",
            "Do NOT repeat `retro/reflect` in this loop: its commits would land after the holistic review and make that report stale.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "The project's constitution (`.claude/rules/constitution.md`, written by the",
        0,
        [
            'The project\'s constitution (`.claude/rules/constitution.md`, written by the human) binds the whole iteration: the last judged criterion has a fresh `code-reviewer` check that no baseline rule (`B<n>`) and no **Must** rule is broken, by the diff or by a commit message of the sprint\'s review range (see "The sprint\'s review range" above and "The constitution check" in the manifest of the `holistic-review` phase).',
            'The judge has no shell, so at gate time the orchestrator briefs it with the diff, the `git log` messages of the range (read fresh) and the Must rules inline, or says explicitly "no constitution file" (then only the baseline rules are checked).',
            "It is last among the judged ones so the ids of the others stay put; the engine-checked `sprint-branch` criterion, which needs no judge, is appended after it for the same reason.",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/start.md",
        "The main checkout must be clean first, because `ccpr sprint start`",
        0,
        [
            'The main checkout must be clean first, because `ccpr sprint start` refuses a dirty checkout: commit what step 1 changed in the sprint document by explicit path (`git add .ccpr-docs/project/sprint.md`, then `git commit -m "docs: sprint proposal" -- .ccpr-docs/project/sprint.md`).',
            "Then run `ccpr sprint start --json` and read the `sprint` and `sprint_worktree` fields.",
            "It creates the sprint and its worktree `../<project-folder>.worktrees/<run-id>` on a new branch `sprint/<name>`, started from the branch that is checked out (the base branch, recorded as `sprint_base`), and runs `commands.setup` in it; the main checkout stays on the base branch.",
            "It is idempotent within an iteration: a re-run returns the sprint already recorded and changes no branch and no worktree.",
            "Use that exact name below.",
            "The sprint worktree stays until `ccpr decide` merges the sprint branch into the base branch and removes it, or discards the sprint (`discard-sprint`, which removes the worktree and keeps the sprint branch).",
        ],
    ),
    (
        "src/ccpr/data/phases/p5-sprint/start.md",
        "Hand-off: tell the human they may now run ccpr sprint run in a terminal (it",
        0,
        [
            "Hand-off: tell the human they may now run ccpr sprint run in a terminal (it cannot be started from a Claude Code session; do not run it yourself), and that nobody should work in the main checkout or in the sprint worktree while it runs.",
        ],
    ),
    (
        "src/ccpr/data/recipes/software-project.md",
        "**p5-sprint** -- build the next slice. Repeats once per sprint (the",
        0,
        [
            "**p5-sprint** -- build the next slice.",
            "Repeats once per sprint (the human decides after each one whether to run another): plan the sprint from the backlog (with the dependencies between items), start it with the human (questions answered, items set `ready`), build the ready items one by one without a human present (test-first in a worktree per item, reviewed, judged by `qa-tester`, merged into the sprint's own branch in the sprint's own worktree, set `done`; a question goes into the ticket), close the sprint with the human, a retro, then a whole-sprint review.",
            "The main checkout stays on the branch the sprint started from; the human's decision after it merges the sprint branch into that branch and removes the sprint worktree.",
            "A run that started its sprint before the sprint moved into its own worktree finishes the old way, with the sprint branch checked out in the main checkout.",
            "The result is `.ccpr-docs/project/sprint.md`, overwritten by each sprint.",
            "See the manifest of the `p5-sprint` phase.",
        ],
    ),
    # ---- IC-316 ----
    (
        "docs/adr/0013-one-worktree-per-run.md",
        "> **Note 13.11.2026 (IC-316):** the runner's headless sessions start in the",
        0,
        [
            "**Note 13.11.2026 (IC-316):** the runner's headless sessions start in the main checkout (the project root), not in the sprint worktree as this decision says.",
            "They reach the sprint branch with `git -C <sprint worktree>` under allow rules that name that exact path.",
            "A session whose working directory is a worktree is unchecked (decision 8), and the worktree has no `.claude/settings.local.json`.",
            "The runner checks both checkouts, not the sprint worktree instead of the main checkout: the main checkout clean and on `sprint_base`, the sprint worktree clean and on `sprint/<name>`.",
        ],
    ),
    (
        "docs/adr/0012-sprint-item-worktrees.md",
        "The unattended runner checks both the main checkout and the sprint worktree, and its sessions start in the main",
        0,
        [
            "The unattended runner checks both the main checkout and the sprint worktree, and its sessions start in the main checkout and reach the sprint worktree with `git -C`: the note on decision 7 of ADR 0013 has the reasons.",
        ],
    ),
    (
        "docs/concept.md",
        "**Quarantine through a sprint branch.** `ccpr sprint start` creates `sprint/<n>` in a worktree of its own,",
        0,
        [
            "For a sprint in its worktree the runner checks the main checkout (clean, on the base branch) and the sprint worktree (clean, on `sprint/<n>`), looks for the merge of a finished item in the sprint worktree, and starts its sessions in the main checkout, where they reach the sprint worktree with `git -C`.",
            "For a sprint checked out in the main checkout the runner checks only the main checkout and looks for the merge there.",
            "It records the branch it started on as `start_branch` in its session marker, so a restart notices a session that switched branches.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "It refuses before starting anything unless a `claude` binary is found, a config",
        0,
        [
            "The branch it finds checked out is the branch the runner started on.",
            "For a sprint in its worktree that branch must be the run's base branch (`sprint_base`), else it refuses with `the main checkout is on '<branch>', not on the sprint's base branch '<base>'`, and a run of that layout that records no `sprint_base` is refused too.",
            "The sprint worktree is checked as well: it must exist, be on its sprint branch `sprint/<name>` (not on another branch, not on a detached HEAD), be clean (changes under `.claude/agent-memory/` do not count) and have no git operation in progress; each refusal names the sprint worktree and its path.",
            "For a sprint checked out in the main checkout only the main checkout is checked.",
            "Both checkouts are checked again before each item and after every session, the closing session included.",
            "For a sprint in its worktree the marker also holds `sprint_head_before`, the sprint worktree's head before the session, and the same checks run on the sprint worktree over `<sprint_head_before>..HEAD`; a marker of that layout without `sprint_head_before` is refused, naming the marker.",
        ],
    ),
    (
        "docs/handbook/commands.md",
        "Each session is a headless `claude -p` run in the project root with",
        0,
        [
            "For a sprint in its worktree the item prompt also names the sprint worktree as the place the item is merged into the sprint branch, and an item counts as merged when its merge commit is in that sprint branch; a merge in the main checkout does not count.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "`ccpr sprint run` runs one headless `claude` session per item, one after the",
        0,
        [
            "For a sprint in its own worktree it also holds `sprint_head_before`, the head of the sprint worktree before the session.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| **Hard kill of the runner** (SIGKILL, power loss) | No summary, and `session.json` stays (a SIGKILL in the instant between the session's start and the marker write leaves no marker). The session is in its own process group and may keep running. | Restart the runner. If the marker's process group is still alive it refuses (`a session of this run is still running (pid <pid>, item <id>)`); wait for the session or stop it. After a reboot or power loss the recorded group may belong to an unrelated process: check `ps` for the pid, and if no session of this run runs, the marker is stale and may be removed by hand. If the session is gone, the runner first runs the checks that follow a session over `<head_before>..HEAD` (clean checkout on the branch it starts on, no protected paths changed by a non-engine commit, and for an item marker: `done` only with its merge). For a sprint in its own worktree it runs them on the sprint worktree too, over `<sprint_head_before>..HEAD`, and the merge of a `done` item must be in the sprint branch. Clean: it says `a previous session ended uncleanly; re-checked <head_before>..HEAD: clean` (for a sprint in its own worktree with ` (sprint worktree <sprint_head_before>..HEAD)` added), removes the marker and carries on. Otherwise it refuses with the reason (4.2) and the marker stays. The marker records the branch the runner started on (`start_branch`: the sprint branch for a sprint checked out in the main checkout, the base branch for a sprint in its own worktree), and the restart requires the checkout to be on it: a session that switched branches before the kill makes the runner refuse with `the main checkout is on '<current>', the runner started on '<start_branch>'`. A marker written by an older version has no `start_branch`; for it the branch checked out at the restart counts as before. A marker of a sprint in its own worktree without `sprint_head_before` makes the runner refuse, naming the marker (4.2). |",
        0,
        [
            "For a sprint in its own worktree it runs them on the sprint worktree too, over `<sprint_head_before>..HEAD`, and the merge of a `done` item must be in the sprint branch.",
            "(for a sprint in its own worktree with ` (sprint worktree <sprint_head_before>..HEAD)` added)",
            "(`start_branch`: the sprint branch for a sprint checked out in the main checkout, the base branch for a sprint in its own worktree)",
            "A marker of a sprint in its own worktree without `sprint_head_before` makes the runner refuse, naming the marker (4.2).",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| **A session crashes or ends without a result** | The same park text, with exit code, item state and a branch note: `merged into <branch> and deleted`, `is merged into <branch>`, `is not merged`, `exists with no commits of its own`, `does not exist`. For a sprint in its own worktree `<branch>` is the sprint branch and the merge is looked up in the sprint worktree. After the branch note comes `log: <path>`, the session log relative to the git directory; the park text carries no part of the session output, so a host, address or token the session printed does not reach the work item. | The note tells whether the work landed. |",
        0,
        [
            "For a sprint in its own worktree `<branch>` is the sprint branch and the merge is looked up in the sprint worktree.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| the sprint worktree <path> has uncommitted changes | A sprint in its own worktree: a session left the sprint worktree dirty (`.claude/agent-memory/` does not count) | Commit or stash there; read the log named |",
        0,
        [
            "| the sprint worktree <path> has uncommitted changes | A sprint in its own worktree: a session left the sprint worktree dirty (`.claude/agent-memory/` does not count) | Commit or stash there; read the log named |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| the sprint worktree <path> is on '<branch>', not on the sprint branch '<sprint branch>' (or: is on a detached HEAD) | A session switched branches in the sprint worktree | Check out the sprint branch there |",
        0,
        [
            "| the sprint worktree <path> is on '<branch>', not on the sprint branch '<sprint branch>' (or: is on a detached HEAD) | A session switched branches in the sprint worktree | Check out the sprint branch there |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| the sprint worktree <path>: (the git operation, for example a merge is in progress) | A session left git busy in the sprint worktree | Finish or abort it there (2.2) |",
        0,
        [
            "| the sprint worktree <path>: (the git operation, for example a merge is in progress) | A session left git busy in the sprint worktree | Finish or abort it there (2.2) |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| the sprint worktree <path> does not exist -- a human must restore it | The sprint worktree is gone, at the start or after a session | Restore the sprint worktree on the sprint branch by hand, then start again |",
        0,
        [
            "| the sprint worktree <path> does not exist -- a human must restore it | The sprint worktree is gone, at the start or after a session | Restore the sprint worktree on the sprint branch by hand, then start again |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| the main checkout is on '<branch>', not on the sprint's base branch '<base>' | A start for a sprint in its own worktree found the main checkout on another branch than the run's `sprint_base`. Nothing was started. | Check out the base branch |",
        0,
        [
            "| the main checkout is on '<branch>', not on the sprint's base branch '<base>' | A start for a sprint in its own worktree found the main checkout on another branch than the run's `sprint_base`. Nothing was started. | Check out the base branch |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| run '<run>' has its sprint in a worktree but records no sprint_base | The run file of a sprint in its own worktree lacks `sprint_base`. Nothing was started. | Look at the run file; a human decides |",
        0,
        [
            "| run '<run>' has its sprint in a worktree but records no sprint_base | The run file of a sprint in its own worktree lacks `sprint_base`. Nothing was started. | Look at the run file; a human decides |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| a session changed protected paths in the sprint worktree (<paths>); a human must look | The same for a commit on the sprint branch, where no commit counts as the engine's own because the engine commits only on the main checkout's branch | `git -C <sprint worktree> log -- <path>`, decide. Only a human changes these. |",
        0,
        [
            "| a session changed protected paths in the sprint worktree (<paths>); a human must look | The same for a commit on the sprint branch, where no commit counts as the engine's own because the engine commits only on the main checkout's branch | `git -C <sprint worktree> log -- <path>`, decide. Only a human changes these. |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| a previous session ended uncleanly and its marker <path> has no sprint_head_before | A start for a sprint in its own worktree found a marker without `sprint_head_before`. Nothing was started; the marker stays. | Look at the sprint worktree, then remove the marker by hand and start again |",
        0,
        [
            "| a previous session ended uncleanly and its marker <path> has no sprint_head_before | A start for a sprint in its own worktree found a marker without `sprint_head_before`. Nothing was started; the marker stays. | Look at the sprint worktree, then remove the marker by hand and start again |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| <id> is done but item/<id> is not merged into '<branch>' | Set `done` without a merge commit naming `(<id>)` in the sprint (for a sprint in its own worktree: in the sprint branch of the sprint worktree, a merge in the main checkout does not count) | Check it; `close-stories` can reopen it with `item set <id> --state open` |",
        0,
        [
            "| <id> is done but item/<id> is not merged into '<branch>' | Set `done` without a merge commit naming `(<id>)` in the sprint (for a sprint in its own worktree: in the sprint branch of the sprint worktree, a merge in the main checkout does not count) |",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| the session marker <path> is unreadable or malformed | `session.json` is not the JSON object the runner writes (`start_branch` or `sprint_head_before`, if present, must be a non-empty string) | Look at the file; remove it only if no session of the run is running |",
        0,
        [
            "`session.json` is not the JSON object the runner writes (`start_branch` or `sprint_head_before`, if present, must be a non-empty string)",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "Before starting anything the runner refuses (exit `1`) if: no `claude` binary",
        0,
        [
            "For a sprint in its own worktree it also refuses if the main checkout is not on `sprint_base` or the sprint worktree is missing, dirty, busy or not on the sprint branch.",
        ],
    ),
    (
        "docs/handbook/storage.md",
        "| `<git common dir>/ccpr/runner/<run id>/session.json` | The headless session of `ccpr sprint run` that is running (or ended without its checks): `pid` and `pgid` of the session leader, `item` (`final` for the closing session), `head_before`, `start_branch` (the branch the runner started on; a marker of an older version has none) and, for a sprint in its own worktree, `sprint_head_before` (the sprint worktree's head before the session; left out otherwise). | `ccpr sprint run`: written before a session starts, removed after the checks that follow it ran. An interrupted or killed runner leaves it; the next start re-checks it or refuses ([ending a run](ending-a-run.md)). |",
        0,
        [
            "and, for a sprint in its own worktree, `sprint_head_before` (the sprint worktree's head before the session; left out otherwise).",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "`ccpr sprint run` runs one headless `claude` session per item, one after the",
        0,
        [
            "`ccpr sprint run` runs one headless `claude` session per item, one after the other.",
            "A human starts it in a terminal, never a Claude Code session.",
            "The runner keeps no state between calls except one marker while a session runs.",
            "It leaves the item states in the tracker, the branches `item/<id>` and worktrees `../<project>.worktrees/<id>`, the sprint document, and one log per session under `<git common dir>/ccpr/runner/<run id>/` (local, never committed).",
            "Before each session (items and the closing session) the runner writes `session.json` next to the logs: the session's process group (`pid`, `pgid`), the `item` (`final` for the closing session), the `head_before` it started from and the `start_branch` the runner started on.",
            "The runner removes it once the checks after that session ran (4.2), also when they stop the run.",
            "A run that ends by an interrupt or a kill leaves it, because those checks did not run.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| **Hard kill of the runner** (SIGKILL, power loss) | No summary, and `session.json` stays (a SIGKILL in the instant between the session's start and the marker write leaves no marker). The session is in its own process group and may keep running. | Restart the runner. If the marker's process group is still alive it refuses (`a session of this run is still running (pid <pid>, item <id>)`); wait for the session or stop it. After a reboot or power loss the recorded group may belong to an unrelated process: check `ps` for the pid, and if no session of this run runs, the marker is stale and may be removed by hand. If the session is gone, the runner first runs the checks that follow a session over `<head_before>..HEAD` (clean checkout on the branch it starts on, no protected paths changed by a non-engine commit, and for an item marker: `done` only with its merge). For a sprint in its own worktree it runs them on the sprint worktree too, over `<sprint_head_before>..HEAD`, and the merge of a `done` item must be in the sprint branch. Clean: it says `a previous session ended uncleanly; re-checked <head_before>..HEAD: clean` (for a sprint in its own worktree with ` (sprint worktree <sprint_head_before>..HEAD)` added), removes the marker and carries on. Otherwise it refuses with the reason (4.2) and the marker stays. The marker records the branch the runner started on (`start_branch`: the sprint branch for a sprint checked out in the main checkout, the base branch for a sprint in its own worktree), and the restart requires the checkout to be on it: a session that switched branches before the kill makes the runner refuse with `the main checkout is on '<current>', the runner started on '<start_branch>'`. A marker written by an older version has no `start_branch`; for it the branch checked out at the restart counts as before. A marker of a sprint in its own worktree without `sprint_head_before` makes the runner refuse, naming the marker (4.2). |",
        0,
        [
            "**Hard kill of the runner** (SIGKILL, power loss)",
            "No summary, and `session.json` stays (a SIGKILL in the instant between the session's start and the marker write leaves no marker).",
            "The session is in its own process group and may keep running.",
            "Restart the runner.",
            "If the marker's process group is still alive it refuses (`a session of this run is still running (pid <pid>, item <id>)`); wait for the session or stop it.",
            "After a reboot or power loss the recorded group may belong to an unrelated process: check `ps` for the pid, and if no session of this run runs, the marker is stale and may be removed by hand.",
            "If the session is gone, the runner first runs the checks that follow a session over `<head_before>..HEAD` (clean checkout on the branch it starts on, no protected paths changed by a non-engine commit, and for an item marker:",
            "`done` only with its merge).",
            "Clean: it says `a previous session ended uncleanly; re-checked <head_before>..HEAD: clean` (for a sprint in its own worktree with ` (sprint worktree <sprint_head_before>..HEAD)` added), removes the marker and carries on.",
            "Otherwise it refuses with the reason (4.2) and the marker stays.",
            "The marker records the branch the runner started on (`start_branch`: the sprint branch for a sprint checked out in the main checkout, the base branch for a sprint in its own worktree), and the restart requires the checkout to be on it: a session that switched branches before the kill makes the runner refuse with `the main checkout is on '<current>', the runner started on '<start_branch>'`.",
            "A marker written by an older version has no `start_branch`; for it the branch checked out at the restart counts as before.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| **A session crashes or ends without a result** | The same park text, with exit code, item state and a branch note: `merged into <branch> and deleted`, `is merged into <branch>`, `is not merged`, `exists with no commits of its own`, `does not exist`. For a sprint in its own worktree `<branch>` is the sprint branch and the merge is looked up in the sprint worktree. After the branch note comes `log: <path>`, the session log relative to the git directory; the park text carries no part of the session output, so a host, address or token the session printed does not reach the work item. | The note tells whether the work landed. |",
        0,
        [
            "**A session crashes or ends without a result**",
            "The same park text, with exit code, item state and a branch note:",
            "After the branch note comes `log: <path>`, the session log relative to the git directory;",
            "the park text carries no part of the session output, so a host, address or token the session printed does not reach the work item.",
            "`merged into <branch> and deleted`, `is merged into <branch>`, `is not merged`, `exists with no commits of its own`, `does not exist`.",
            "The note tells whether the work landed.",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| **A session exceeds `--timeout`** (default 10800 s) | Its process group is killed. The runner judges the item like any other: usually `session ended without result (exit timeout, state in-progress); <branch note>; log: <path>`, and parks it with `item ask`. | Read the log. The item is `open` with this question. |",
        0,
        [
            "usually `session ended without result (exit timeout, state in-progress); <branch note>; log: <path>`",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| session ended without result | Read the log and the branch note; the item is `open` with this question |",
        0,
        [
            "Read the log and the branch note; the item is `open` with this question",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| the session marker <path> is unreadable or malformed | `session.json` is not the JSON object the runner writes (`start_branch` or `sprint_head_before`, if present, must be a non-empty string) | Look at the file; remove it only if no session of the run is running |",
        0,
        [
            "the session marker <path> is unreadable or malformed",
            "Look at the file; remove it only if no session of the run is running",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "| <id> is done but item/<id> is not merged into '<branch>' | Set `done` without a merge commit naming `(<id>)` in the sprint (for a sprint in its own worktree: in the sprint branch of the sprint worktree, a merge in the main checkout does not count) | Check it; `close-stories` can reopen it with `item set <id> --state open` |",
        0,
        [
            "Check it; `close-stories` can reopen it with `item set <id> --state open`",
        ],
    ),
    (
        "docs/handbook/ending-a-run.md",
        "Before starting anything the runner refuses (exit `1`) if: no `claude` binary",
        0,
        [
            "Before starting anything the runner refuses (exit `1`) if: no `claude` binary is found (`CCPR_CLAUDE_BIN`, then `PATH`); the run is not open or not at a step that declares `unattended: true`; no sprint is recorded; the tracker cannot write `open`, `in-progress`, `resolved` and `done` (with `youtrack`: missing `state_map` entries, each named); or the checkout is not clean on a branch, git is busy, or an `item/*` branch is checked out.",
            "A run the installed ccpr cannot continue gives exit 4.",
            "A non-positive `--timeout` or a missing `ccpr.config.yml` is a usage error (exit 2).",
        ],
    ),
    (
        "docs/handbook/storage.md",
        "| `<git common dir>/ccpr/runner/<run id>/session.json` | The headless session of `ccpr sprint run` that is running (or ended without its checks): `pid` and `pgid` of the session leader, `item` (`final` for the closing session), `head_before`, `start_branch` (the branch the runner started on; a marker of an older version has none) and, for a sprint in its own worktree, `sprint_head_before` (the sprint worktree's head before the session; left out otherwise). | `ccpr sprint run`: written before a session starts, removed after the checks that follow it ran. An interrupted or killed runner leaves it; the next start re-checks it or refuses ([ending a run](ending-a-run.md)). |",
        0,
        [
            "`<git common dir>/ccpr/runner/<run id>/session.json`",
            "The headless session of `ccpr sprint run` that is running (or ended without its checks):",
            "`pid` and `pgid` of the session leader, `item` (`final` for the closing session), `head_before`, `start_branch` (the branch the runner started on; a marker of an older version has none) and, for a sprint in its own worktree, `sprint_head_before` (the sprint worktree's head before the session; left out otherwise).",
            "`ccpr sprint run`: written before a session starts, removed after the checks that follow it ran.",
            "An interrupted or killed runner leaves it; the next start re-checks it or refuses ([ending a run](ending-a-run.md)).",
        ],
    ),
]


@pytest.mark.parametrize(
    "path, first, nth, sentences", BLOCKS, ids=[f"{b[0].split('/')[-1]}:{b[1][:40]}" for b in BLOCKS]
)
def test_every_pinned_sentence_is_still_in_its_block(path, first, nth, sentences):
    block = find_block(REPO_ROOT / path, first, nth)
    if first.startswith(">"):
        block = block.replace(" > ", " ")  # a quoted note wraps with `>`

    for sentence in sentences:
        assert sentence in block
