# Recipe: tutor

A tutoring session. You want to understand something (a piece of code, a
concept, a design decision), not change it. One phase, no work item, nothing
is shipped. The orchestrator (your main Claude Code session) explains
directly and never edits a file.

Related pages: [commands](../commands.md) (syntax, who may run what),
[ending a run](../ending-a-run.md) (abandon, failed gates),
[storage](../storage.md) (what lives where).

## When to use it

| Use `tutor` when | Use something else when |
| --- | --- |
| You want a walkthrough of code or a concept | You want a bug fixed: [bugfix](bugfix.md) |
| You need a design decision explained before you touch it | You want a feature built: [software-project](software-project.md) |

If the real goal turns out to be a change, the orchestrator says so and
recommends the matching recipe instead of quietly starting to edit.

## Starting the run

```
ccpr runs start tutor
```

Run it yourself in a terminal, or ask the orchestrator to run it in your
session. The recipe takes no work item and no milestone: `--work-item` and
`--milestone` are refused. Flags, exit codes and who may run what:
[commands](../commands.md#ccpr-runs-start).

The engine records the state of the working tree when the run starts (see
[the read-only check](#the-read-only-check)). Then tell the orchestrator what
you want to understand.

## The phase

| Phase | Who works | You decide | Result |
| --- | --- | --- | --- |
| `explain` | the orchestrator; no phase team | what to learn, at what level; when you have understood | nothing in the project |

No subagent is part of the phase team. Only the always-available core pack
(`project-guide`, `wingman`, `Explore`, `claude-code-guide`) can be started
while the run is open.

What the orchestrator does in the one step:

1. Finds out what you want to understand and your current level. It asks if
   either is unclear.
2. Reads the real code or docs before it explains anything.
3. Explains top-down: the big picture first, then details, with small examples
   taken from your codebase, not invented ones.
4. Checks your understanding with a question before it moves on.
5. Offers deeper dives into parts you might want more on.

If it notices something out of scope while reading (a bug, a risk, a stale
document), it does not fix it. It files the finding to the inbox itself
(a core agent, which does not write files, would not) and tells you.

## The read-only check

The phase is read-only. The first gate compares the working tree with the
state at the start of the run and fails if any file changed, tracked or
untracked. Not counted: engine state under `.ccpr-state/`, agent memory under
`.claude/agent-memory/` and files ignored by git. A change that was already
there before the run started does not matter, only a change during it.

The check is enforced at the gate, not while editing. If it fails, revert the
change and run the gate again. Each failed attempt counts; the third failure in
a row opens a decision only you can answer
([commands](../commands.md#ccpr-decide)).

## How it ends

Two gates, one after the other:

1. The orchestrator marks the step done (`ccpr step done explain`) and runs
   `ccpr gate`. The only criterion is the read-only check. It passes and, as
   this is the last phase, the definition of done becomes due.
2. The next `ccpr gate` presents one manual criterion: **"User confirms the
   concept is understood"**. Only you can confirm it.
   - In a terminal, `ccpr gate` asks `[y/n]`.
   - In a Claude Code session the orchestrator runs
     `ccpr gate-manual --judge 'dod[0]=pass'`. An `ask` rule turns this into a
     permission prompt for you. Approve it only if you really understood. If your
     session mode cannot show a permission prompt, answer in a terminal; see
     [commands](../commands.md#who-may-run-what).

Answering `n` counts as a failed gate attempt. Press Ctrl-C or use
`--non-interactive` to leave without answering.

When that passes, the run closes with the result `done`. If you are not done,
keep asking before you confirm. To leave without confirming, use
`ccpr runs abandon <run-id> --reason <text>`
([ending a run](../ending-a-run.md#34-ccpr-runs-abandon-and-the-item-reset)).

## What it leaves

- The run file `.ccpr-state/runs/tutor-<4 hex>.md` with `status: closed`.
- Engine commits only, `chore(ccpr): <run> ...` (start, step done, gate
  results, close). No document, no code commit, no work item.
- Possibly inbox findings filed by the orchestrator (waiting in
  `.ccpr-state/inbox/incoming/` until `ccpr inbox ingest`).

## Pitfalls

- **A change makes the gate fail.** Also an accidental one, such as a
  formatter run by an editor or a file the orchestrator created. Revert it.
- **Confirming too early.** The manual criterion is your own statement. The
  engine does not test understanding.
- **Expecting a fix.** The orchestrator files what it finds and moves on. For
  a change, start [bugfix](bugfix.md) or another recipe.
- **Expecting a document.** The recipe produces no notes. Ask for a summary in
  the conversation if you want one, and save it yourself.
