---
id: review
agent: code-reviewer
model: opus
constraints:
  - "Review the whole range from iteration_base to HEAD, not just the latest commit or the latest step's diff."
  - "You do not write files, by instruction: return the full report as your result. Do not attempt to write docs/reviews/ yourself."
---
Orchestrator, before delegating this step:

1. Run `ccpr status --json` for this run's `run`, `phase`, `iteration`
   and `iteration_base`.
2. Capture the project's current HEAD sha once (`git rev-parse HEAD`)
   and produce `git diff <iteration_base>..<that HEAD>` (or the
   equivalent changed-file list for a very large diff).
3. Also produce the commit messages of the range:
   `git log --format='%h %B' <iteration_base>..<that HEAD>` (the reviewer
   has no shell). Say explicitly "no constitution file" if
   `.claude/rules/constitution.md` does not exist, otherwise hand over its
   `## Must` rules inline (the reviewer has no shell and must not guess).
4. Brief `code-reviewer` with that diff (or file list), those messages, plus the same
   context a normal review gets -- this is a whole-iteration review,
   so say so explicitly: findings that only show up across multiple
   commits (a later commit undoing an earlier fix, a cross-cutting
   concern no single commit's diff made obvious) are exactly what this
   step is for, not a repeat of each commit's own review.

Agent, review the given range as one whole change, using your usual
Review Checklist and Output Format. If the project has a constitution
(`.claude/rules/constitution.md`), check the diff and the commit messages
against its Must rules: a broken Must rule is a Critical finding naming the
rule id (`C<n>`), a Should rule at most a Note. If the constitution has a
filter rule for findings about what an agent could do, judge each such finding
against it; one that fails it is listed under Notes as wont-do with one
sentence. It does not count toward the verdict and is not an out-of-scope
finding, so it is neither fixed nor filed. Do not narrow the review to only
the most recent commit. Your `### Verdict` line still ends the report:
`Approve` or `Approve with notes` means nothing found that blocks the
gate; `Changes required` means it does.

Orchestrator, once the report comes back:

1. If HEAD moved since step 2 (a concurrent change landed), recompute
   the diff against the new HEAD and re-run this step -- a report
   reviewing a commit that's no longer HEAD stops satisfying the
   phase's `fresh_head` exit criterion once files outside `.ccpr-state/`
   changed since.
2. Write `docs/reviews/<run>-<phase>-<iteration>.md` (substituting the
   actual values from step 1) with YAML frontmatter:
   - `base_commit`: the `iteration_base` from step 1
   - `reviewed_head`: the full HEAD sha from step 2
   - `verdict`: `passed` if the report's `### Verdict` line is
     `Approve` or `Approve with notes`, else `failed`
   followed by the agent's report verbatim (its `### Critical`,
   `### Important`, `### Notes` and `### Verdict` sections satisfy this
   phase's report-sections check).
3. File any `Out-of-scope findings` the report lists under
   `.ccpr-state/inbox/incoming/` yourself -- `code-reviewer` never
   writes there directly (see its Operating Rules).

This step produces the report; it does not judge it. The phase's
the phase's verdict criterion (`review`, `fresh: true`) is a separate,
later invocation of `code-reviewer` at gate time, briefed with its own
`check` text -- verify the written report's `base_commit` field equals
`iteration_base` and its verdict still holds, not a re-run of this step's
prompt. The same goes for the phase's constitution criterion: brief that
fresh judge with the diff and the `git log` messages of
`iteration_base..HEAD` (read fresh), and say explicitly "no constitution
file" or hand over the Must rules inline; it has no shell and must not guess
which of the two is the case.
