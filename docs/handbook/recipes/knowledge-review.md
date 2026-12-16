# Recipe: knowledge-review

Checks what your agents are told against the current code: the rules in `.claude/rules/` (also in subdirectories), the agents' `MEMORY.md` files in `.claude/agent-memory/` and `.ccpr-docs/project/stack.md`. Every entry gets a verdict with evidence. You decide each proposed change, then ccpr writes the accepted ones and commits them, one commit per file.

Related pages: [storage](../storage.md#what-stays-current-what-is-a-log-what-can-go) (what stays current), [project-setup](project-setup.md) (where `stack.md` and the stack blocks come from), [backlog-review](backlog-review.md) (the same pattern for work items), [ending a run](../ending-a-run.md) (abandon, abort).

## When to use it

These files mostly grow. Each retro may add up to three entries, and nothing else checks later whether an entry still holds. Start the recipe:

- after a ccpr upgrade, since entries about an older version may be stale;
- when a retro reports that a `MEMORY.md` is over its limit (200 lines or 25 KB): an instinct was not written for that reason;
- before a release;
- when rule files keep growing, because they have no limit.

Run it by hand. Nothing starts it for you.

```
ccpr runs start knowledge-review
```

The recipe has no work item (`work_item.mode: none`), no worktree and no `requires`: it starts with an open inbox. Run it with a human at the keyboard. Without one, `check` stops before it collects anything, and `propose` never decides.

## What happens

Three phases: `knowledge-check`, `knowledge-apply` and `retro`.

| Step | What happens | You |
| --- | --- | --- |
| `check` | The orchestrator splits every file into entries and writes them, with the evidence it can collect (item states, whether named paths and commands exist, versions), to files outside the project. One `code-reviewer` per batch, in parallel, gives each entry a verdict with evidence. The orchestrator then verifies every quote and item id itself. | Nothing |
| `propose` | Writes every change, numbered, with the full text before and after and the evidence, to a file outside the project and gives you its path. In the conversation it leads with the changes that need thought, then offers the rest as packages with a recommendation. Keeps are only counted. | Decide the few real questions, then the packages |
| `apply` | Writes the accepted changes, commits each file alone and writes the report. | Read the result |
| `retro` (own phase) | Reflects on the run and applies 0-3 instincts without asking you. | Read the list at the end |

The `code-reviewer` has no shell and writes no file, by instruction. The orchestrator therefore writes the entries and the evidence and records the returned verdicts in a directory outside the project.

### The verdicts

| Verdict | Needs | Result |
|---|---|---|
| `keep` | a `path:line` that shows the entry holds | stays |
| `keep`, no evidence either way | what was searched; also for an entry that records a decision or a wish | stays |
| `correct` | the current value with its source, and the proposed text | replaces the entry; a value that another file owns (a version, a command, a count) becomes a pointer to that file |
| `merge` | the entries of one file and the merged text | replaces the entries |
| `drop` | quoted evidence that covers every condition of the entry | removed |

A `drop` may rest only on a text that repeats the entry for the same reader, on a fix since (an item or commit and the code line that proves it), or on a premise that is gone (the file, field or command no longer exists). Age and an old incident are never evidence. An entry that is only partly covered is shortened with `correct`, not dropped. A text that nobody loads, such as a handbook page or an ADR, does not replace a rule, and a text only the orchestrator reads does not replace an entry in a subagent's `MEMORY.md`; such an entry stays, or becomes a short pointer if you accept it.

### What needs thought

A change is asked on its own, with its full text, when it:

- drops an entry of a rule file or a `MEMORY.md`, or an `## Agent Rules` bullet of `stack.md` (an agent loads its copy in the block); other drops in `stack.md` are routine;
- corrects or merges entries into a text that demands less than they did, because an obligation, prohibition or condition is missing (a changed value, name or pointer does not count; a merge that loses nothing is routine; when `propose` cannot tell, it asks);
- is a stack block that differs from the live block in a way no proposal explains (any `drift`, also where a proposal exists, because you have not seen that difference through it), is over 40 lines or has no bullet left.

Everything else comes as a package with a recommendation, the counts and one line per number. You can accept a package, decline it, answer `all but` or `only` with numbers of that package (`3, 7-9`), or go through the files one by one at any time. Any other free text is asked again. No answer means no change, and every number gets its own recorded line.

### The stack blocks

`specialize` writes a managed block at the top of an agent's `MEMORY.md`, a copy of that agent's bullets in `stack.md`. If a block differs from `stack.md`, `propose` shows the difference as its own numbered change: "the block of <agent> is rewritten from `stack.md`", with the full block before and after. The same number follows a change to a bullet of that agent in `stack.md`. Blocks are decided last, after all other answers. A block whose text differs from what was shown (you declined a bullet of that agent) is shown again in full and asked again, unless it ends up equal to the live block, which is then not asked; you can also leave out single bullets to shorten it. A block is rewritten only if you accept its number, and never by hand inside the block. A difference can come from a draft you declined earlier in `specialize`; the proposal says so, and you can leave it.

## What it changes and what it never changes

It changes only what you accepted, in these files: `stack.md`, the rule files, the `MEMORY.md` files and the managed blocks in them.

It never changes:

- `.claude/rules/constitution.md`: a stale constitution rule is only reported. The `knowledge-apply` gate fails if the file changes.
- the `## Stated` section of `stack.md`: a contradiction with the code is only reported.
- `ccpr.config.yml`, `.ccpr-custom/`, the work items, the agent definition files, your personal Claude Code memory and any other file in an agent-memory directory (listed as not checked).

A project without some of these files is fine: a missing file is recorded as not present.

## Rough cost

For about 350 entries (this repository: 164 rule entries, 93 in `MEMORY.md` files, 98 in `stack.md`) expect about 20 agent starts, one per batch of at most 15 entries. That figure is an estimate from the plan. The first real run checked 298 entries with 20 reviewers and proposed 60 changes in 17 files. The questions of `propose` come on top, at most four per call.

## How it ends

1. The `knowledge-check` gate has only the `read-only` check: it fails if the working tree changed during the phase.
2. The `knowledge-apply` gate has three criteria: the report must exist with its six sections, the constitution, `ccpr.config.yml` and `.ccpr-custom/` must be unchanged, and a manual one, your confirmation that you decided every proposed change, or that none was proposed. See [`ccpr gate`](../commands.md#ccpr-gate).
3. `retro` writes `.ccpr-docs/retros/<run>-retro-0.md`.

## What it leaves behind

- One commit per changed file, `docs: prune <file>`, with a line per entry (verdict, reason, evidence). A commit that drops or merges an instinct carries `Instinct-Revoked:` trailers; `git log --grep='Instinct-Revoked'` lists them.
- The report `.ccpr-docs/reviews/<run>-knowledge.md` with `## Summary`, `## Changes`, `## Kept`, `## Not checked`, `## Constitution` and `## Reported for later`. `## Changes` holds the full text before and after of every change.
- The retro report under `.ccpr-docs/retros/`.

### Restoring one entry

To bring back one dropped or changed entry, take its original text from `git show <commit>^:'<file>'` (the commit is named in `## Changes` of the report; the text before in the report may have a replaced value, such as a name), put it back into the file and commit it. To undo a whole file, `git revert` its commit. After `ccpr cleanup` removed the report of the closed run, read it with the command in [storage](../storage.md#what-stays-current-what-is-a-log-what-can-go).

## Pitfalls

- **Other open runs.** A run with a worktree does not see the commits made here until `ccpr runs land` is run in it. `propose` names those runs.
- **The scratch files live outside the project.** If only the changes file is gone, `propose` writes it again. If `verdicts.md` is gone, for example in a new session, `propose` stops and tells you; do not guess: end the run with `ccpr runs abandon <run> --reason <why>` and start it again.
- **A file you changed meanwhile is skipped.** `apply` writes a file only if it has no uncommitted change and still has the content `check` read; if it changed, `apply` compares entry by entry and skips an entry whose text changed or had a name or secret replaced.
- **The report carries no address, hostname, port, token or login.** `apply` checks it before it is committed.
