# 0008 Project knowledge: instincts are reviewed commits in native Claude Code locations

- Status: Accepted
- Date: 04.10.2026

## Context

What a project learns while it works with ccpr (a convention, a recurring
mistake, a fact about its stack) has to reach the agents that run next.
Claude Code is documented to load two kinds of project knowledge itself
(not verified live): a subagent's persistent memory (`memory: project` in
the agent definition, stored under `.claude/agent-memory/<agent>/`) and
project rules under `.claude/rules/`. Both are plain Markdown in the
project repository, so they are versioned and reviewable with the code.

## Decision

**An instinct is an incorporated change, not a stored rule.** It has no
confidence score, no decay and no store of its own. It is a small edit to a
file Claude Code already reads, made as one commit.

**Targets.** The `retro` phase (`phases/retro/`) picks 0-3 instincts per
run, each for exactly one target:

- knowledge one agent needs: that agent's
  `.claude/agent-memory/<agent>/MEMORY.md`, under `## Instincts`, below the
  managed stack block. Every shipped agent declares `memory: project`
  (`agents/*.md`, line 6);
- knowledge for the orchestrator: a topic file under `.claude/rules/`;
- a change to the process (a local recipe or phase under `.ccpr-local/`):
  never applied, only proposed to the human in the retro report, because it
  changes what the engine enforces. Nothing under `.ccpr/` is ever a target.

"Nothing learned" is a valid, complete result. The phase never fills a
quota.

**Visibility through git.** Each applied instinct is its own commit with an
`Instinct: <short description>` trailer. A wrong instinct is reversed by a
later commit with `Instinct-Revoked: <short description>` (since 16.12.2026 the
trailer also marks an instinct that `knowledge-review` dropped or merged, so it no
longer means only "wrong"). The list of
instincts written by retro is `git log --grep="^Instinct:"`, not a
maintained file; the retro report
`docs/retros/{run}-{phase}-{iteration}.md` also lists them. The human can
revert any instinct commit.

Lines an agent writes into its own memory during a sprint are not instincts.
`close-stories` commits them separately as `docs: agent memory`, without the
trailer (`phases/p5-sprint/close-stories.md`, step 7). They share the same
load limit.

**The orchestrator writes them.** Only the orchestrator sees the whole
session, including what the human corrected. A subagent could write only its
own memory directory.

**Where retro runs.** `p4-planning`, `p5-sprint` and `p6-qa` reference the
step `retro/reflect`; the `bugfix` and `inbox-triage` recipes end with the
`retro` phase. The `tutor` and `project-setup` recipes have no retro. In `inbox-triage`, an
instinct the human decided on follows the same rules and commit form
(`phases/inbox-sight/transfer.md`).

**Write protection.** *Superseded by [ADR 0010](0010-wall-check-request.md): the state guard that covered `.claude/agent-memory/**` and
`.claude/rules/**` ([0001](0001-write-protection-layers.md)) is gone. The gate criterion `unchanged` flags a change to `.claude/rules/**` outside a phase that declares it in `may_change` (`retro` does), and agent memory is a request. Since 25.11.2026 (IC-395) only the constitution is protected among the rules; see the addendum at the end.* The reflect step adds its own:
no writing into the managed stack block or any other file of a memory
directory, and no writing `.claude/rules/constitution.md` (only the human
changes the constitution).

**Instincts are the orchestrator's own wording.** At most 300 characters,
never copied from an agent output, review report, work item or other
document, because instincts load into every future agent run.
According to the shipped phase text, `MEMORY.md` is the one file of a
memory directory Claude Code loads for a subagent, up to its first 200 lines
or 25 KB (not verified live). An instinct that would exceed it is
not written; the report lists it as not written and the human is told.

**Project knowledge never flows back into ccpr automatically.** Knowledge
stays in the project. Nothing in ccpr reads a project's rules or agent memory
and sends them upstream.

**No external memory system.** ccpr adds no memory service or dependency; its
requirements stay Python and git ([README](../../README.md), Requirements).

## Consequences

- Knowledge is reviewed like code: every instinct is a diff with a reason
  and can be reverted.
- Claude Code is expected to load the knowledge natively (not verified
  live); ccpr needs no loader and no store to keep consistent.
- An instinct is only as good as the orchestrator's judgement; the human's
  check is the end-of-step list and the right to revert.
- Memory grows by hand-sized lines, so a `MEMORY.md` that reaches its limit
  needs pruning by the human.

## Not built

- A deny list or review step for contributing project knowledge upstream.
  Today nothing flows upstream, so nothing needs filtering.
- Knowledge shared across projects. What proves useful in one project is
  reworded by a human for another.

## Alternatives considered

- **A confidence-scored instinct store with decay.** Rejected: a second
  store beside the native locations, with scores and decay to maintain and
  nothing Claude Code loads on its own. A plain reviewed commit carries the
  same information (what, why, when) without it.
- **An external memory system.** Rejected: another dependency and another
  place for knowledge to hide, outside git review.

## Accepted risks

- Nothing checks that the `Instinct:` trailers survive a squash merge. A
  squash that drops them hides instincts from `git log --grep`. ccpr's
  repository ships no CI configuration to host such a check.
- Instincts are written by `retro/reflect`, which runs interactively,
  outside the build loop: the only unattended step today is
  `p5-sprint/build`. The limit that once kept an unattended session from
  writing `.claude/rules/**` (`CCPR_UNATTENDED`,
  [0001](0001-write-protection-layers.md)) is gone ([ADR 0010](0010-wall-check-request.md)).
- An instinct that is wrong or too narrow is caught only when a human reads
  the retro list or a later run revokes it.

## Addendum 25.11.2026 (IC-395): rules are no longer protected paths

Protected is only what sets the measure of a run or holds engine data;
everything else an agent changes lands in git, where the diff shows it and git
reverts it (constitution C6). Among `.claude/rules/**` that is the
constitution alone: the default `unchanged` criterion, `ccpr runs land` and the
sprint runner no longer stop on an instinct or another rule file. The
`may_change: .claude/rules/**` of `retro` and the other phases stays and now
only exempts the constitution. The one list, and the removed IC-390 filter with
what a project must do before moving its layout, are in the addendum of
[ADR 0010](0010-wall-check-request.md).
