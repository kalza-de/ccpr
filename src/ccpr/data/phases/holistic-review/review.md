---
id: review
agent: code-reviewer
model: opus
constraints:
  - "Review the whole range the orchestrator names (see the manifest's \"Determining the range\"), not just the latest commit or the latest step's diff."
  - "You do not write files, by instruction: return the full report as your result. Do not attempt to write .ccpr-docs/reviews/ yourself."
---
Orchestrator, before delegating this step:

1. Run `ccpr status --json` for this run's `run`, `phase`, `iteration`
   and `iteration_base`. If it has `sprint_worktree`, the range is its
   `review_range`: `base` and `head` are read from there; if `review_range` is
   `null`, stop, do not brief `code-reviewer`, and tell the human the
   `review_range_error` (the reason and the way out). Without `sprint_worktree`
   the range is `iteration_base..HEAD`, so `base` is `iteration_base` and `head` is `HEAD`.
2. Capture the sha of `head` once (`git rev-parse <head>`)
   and produce `git diff <base>...<that sha>` (or the
   equivalent changed-file list for a very large diff).
3. Also produce the commit messages of the range:
   `git log --format='%h %B' <base>..<that sha>` (the reviewer
   has no shell). Say explicitly "no constitution file" if
   `.claude/rules/constitution.md` does not exist, otherwise hand over its
   `## Must` rules inline (the reviewer has no shell and must not guess).
   The baseline rules are not handed over: `code-reviewer` has them in its
   start context.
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
finding, so it is neither fixed nor filed. The baseline rules (`B<n>`) that
ccpr ships are in your start context: check the diff and the commit messages
against them too, with or without a constitution file; a broken baseline rule
is a Critical finding naming the rule id (`B<n>`). If your start context holds no baseline rules, or a line saying they are unavailable, say so in your report and do not pass the baseline check. Do not narrow the review to only
the most recent commit. Your `### Verdict` line still ends the report:
`Approve` or `Approve with notes` means nothing found that blocks the
gate; `Changes required` means it does.

Orchestrator, once the report comes back:

1. If `head` moved since step 2 (a concurrent change landed), recompute
   the diff against the new `head` and re-run this step -- a report
   reviewing a commit that's no longer `head` stops satisfying the
   phase's `fresh_head` exit criterion once files outside `.ccpr-state/`
   changed since.
2. Write `.ccpr-docs/reviews/<run>-<phase>-<iteration>.md` (substituting the
   actual values from step 1) with YAML frontmatter:
   - `base_commit`: the `iteration_base` from step 1 or, for a sprint in its worktree, the output of
     `git merge-base <base> <head>`
   - `reviewed_head`: the full sha of `head` from step 2
   - `verdict`: `passed` if the report's `### Verdict` line is
     `Approve` or `Approve with notes`, else `failed`
   followed by the agent's report verbatim (its `### Critical`,
   `### Important`, `### Notes` and `### Verdict` sections satisfy this
   phase's report-sections check), except that each secret value and each piece of personal data is replaced by its role first (a finding keeps its location and kind).
3. File any `Out-of-scope findings` the report lists under
   `.ccpr-state/inbox/incoming/` yourself -- `code-reviewer` never
   writes there directly (see its Operating Rules).

This step produces the report; it does not judge it. The phase's
the phase's verdict criterion (`review`, `fresh: true`) is a separate,
later invocation of `code-reviewer` at gate time, briefed with its own
`check` text -- verify the written report's `base_commit` field is the start of the
range (`iteration_base`, or the fork point of the sprint branch from `base`) and its
verdict still holds, not a re-run of this step's
prompt. The same goes for the phase's constitution criterion: brief that
fresh judge with the diff and the `git log` messages of
the range (`<base>..<head>`, read fresh), and say explicitly "no constitution
file" or hand over the Must rules inline; it has no shell and must not guess
which of the two is the case. The baseline rules need no hand-over: that judge
has them in its start context and checks them by id (`B<n>`). If that judge's start context holds no baseline rules, or a line saying they are unavailable, it must say so in its verdict and must not pass the baseline check.
