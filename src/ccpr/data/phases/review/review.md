---
id: review
agent: code-reviewer
model: opus
constraints:
  - "Review the whole run's diff (the review range of `ccpr status --json`) -- see the orchestrator's prep steps below for the exact range. Do not review the triage note's own commit; it's documentation, not production code."
  - "You do not write files, by instruction: return the full report as your result. Do not attempt to write .ccpr-docs/reviews/ yourself."
---
Orchestrator, before delegating this step:

1. Run `ccpr status --json` for this run's `run` id and read its
   `review_range` field, `base` and `head` (see this phase manifest's
   "Determining the diff range" section for why this, not `iteration_base`,
   is the right range here). If `review_range` is `null`, the range cannot be
   determined: stop, do not brief `code-reviewer`, and tell the human the
   `review_range_error` (the reason and the way out); go on with step 2 only
   when `ccpr status --json` has a `review_range` again.
   If `review_range`'s `base` is `null`, stop, do not brief `code-reviewer`,
   and tell the human that the run started in a repository without a commit,
   so its review range has no base.
   If `review_range_warning` is present, show it to the human and go on with
   step 2 only after the human confirms this range or has switched the main
   checkout (then read `ccpr status --json` again).
2. Capture the sha of `head` (`git rev-parse <head>`) and
   produce `git diff <base>...<that sha>` (or the equivalent
   changed-file list for a very large diff).
3. Also produce the commit messages of the range:
   `git log --format='%h %B' <base>..<that sha>` (the reviewer has
   no shell). Say explicitly "no constitution file" if
   `.claude/rules/constitution.md` does not exist, otherwise hand over its
   `## Must` rules inline (the reviewer has no shell and must not guess). The baseline rules are not
   handed over: `code-reviewer` has them in its start context. Brief `code-reviewer` with the diff
   and those messages.

Agent, review the given diff, using your usual Review Checklist and
Output Format. In particular:
- Does the regression test actually reproduce the bug (would it fail
  without the fix), or is it a trivial assertion that always passes?
- Is the fix minimal and scoped to the bug's stated root cause, or did
  a broader change ride along with it?
- Anything else the diff touches that the fix didn't need to?
- Do the texts that describe the changed behaviour (the orchestrator brief,
  the handbook, step texts) say what the code now does? The reviewer checks
  whether the run updated them; a text left describing the old behaviour is a
  finding.
- If the project has a constitution (`.claude/rules/constitution.md`): does
  the diff or a commit message break one of its Must rules? A broken Must rule
  is a Critical finding naming the rule id (`C<n>`), a Should rule at most a
  Note.
- The baseline rules (`B<n>`) that ccpr ships are in your start context, and
  they apply with or without a constitution file: does the diff or a commit
  message break one of them? A broken baseline rule is a Critical finding
  naming the rule id (`B<n>`). If your start context holds no baseline rules, or a line saying they are unavailable, say so in your report and do not pass the baseline check.
- If the project's constitution (`.claude/rules/constitution.md`) has a filter
  rule for findings about what an agent could do, judge each such finding
  against it; one that fails it is listed under Notes as wont-do with one
  sentence. It does not count toward the verdict and is not an out-of-scope
  finding, so it is neither fixed nor filed.

Your `### Verdict` line still ends the report: `Approve` or `Approve
with notes` means nothing found that blocks the gate; `Changes
required` means it does.

Orchestrator, once the report comes back:

1. Write `.ccpr-docs/reviews/<run>-review.md` (substituting the run id) with
   YAML frontmatter:
   - `base_commit`: the output of `git merge-base <base> <head>` for the
     `base` and `head` read in step 1 above
   - `verdict`: `passed` if the report's `### Verdict` line is
     `Approve` or `Approve with notes`, else `failed`
   followed by the agent's report verbatim (its `### Critical`,
   `### Important`, `### Notes` and `### Verdict` sections satisfy this
   phase's `exit[0]` `sections` check), except that each secret value and each piece of personal data is replaced by its role first (a finding keeps its location and kind).
2. File any `Out-of-scope findings` the report lists under
   `.ccpr-state/inbox/incoming/` yourself -- `code-reviewer` never
   writes there directly.
3. If the report's `### Critical` section lists a finding, ask the human,
   once per Critical finding, whether it is left unfixed. The question names
   the finding by its location and summary and offers the choices "fix it"
   and "leave it unfixed". A Critical finding that breaks a baseline rule is never offered for overruling
   and is always fixed. A Critical finding that breaks a Must rule of the
   constitution is never offered for overruling and is always fixed; the
   question is asked only for the other Critical findings. Only the human's explicit answer to leave it
   unfixed overrules a Critical finding; with no question asked, no answer,
   or the answer to fix it, the finding is fixed in `address-findings` as
   before. When the human answers "leave it unfixed", ask for the reason (free
   text) before recording it. Record the human's reason verbatim, except that each secret value and each piece of personal data is replaced by its role first (a finding keeps its location and kind), in two places: append it to
   `.ccpr-docs/reviews/<run>-review.md` after the reviewer's report, under a
   `### Human decisions` heading that names the finding, so the review gate's
   judges see it, and put the finding and the reason in the briefing of
   `address-findings`.

The fresh `code-reviewer` that judges `exit[1]` is handed the whole review
report, `### Human decisions` included, and told so.

A Critical finding that only the fresh `code-reviewer` that judges `exit[1]`
finds, after the review report was written, is treated like a Critical
finding in the report: the orchestrator offers it to the human with the same
question, "fix it" and "leave it unfixed". A Critical finding of this kind
that breaks a Must rule of the constitution is never offered and is always
fixed. A Critical finding of this kind that breaks a baseline rule is never offered and is always fixed too. On "leave it unfixed" the orchestrator asks for the reason and appends
it verbatim, except that each secret value and each piece of personal data is replaced by its role first (a finding keeps its location and kind), under `### Human decisions` in `.ccpr-docs/reviews/<run>-review.md`,
naming the finding; nobody commits that entry by hand, because `ccpr gate`
commits the review report, the entry included, before it records the pass of
the review gate, so an uncommitted report does not block the landing. With no
answer or the answer to fix it, the `senior-developer` fixes the finding
test-first in follow-up commits outside any step. Either way `ccpr gate` then runs again
with fresh judges, who are handed the whole report, `### Human decisions`
included.

The phase's constitution criterion (exit[2]) is judged later by a fresh
`code-reviewer` with no shell: at gate time, brief it with the diff and the
`git log` messages of the review range (read fresh from `ccpr status --json`,
`address-findings`' own commits included), and say explicitly "no constitution file" or hand over the
Must rules inline. The baseline rules need no hand-over: that judge has them in its start context
and checks them by id (`B<n>`), with or without a constitution file. If that judge's start context holds no baseline rules, or a line saying they are unavailable, it must say so in its verdict and must not pass the baseline check.

This step produces the report; it does not judge it. Proceed to the
`address-findings` step next regardless of the verdict -- its own
instructions are what decide whether there is actually anything to do.
