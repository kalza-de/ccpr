---
id: apply
agent: orchestrator
outputs:
  - .ccpr-docs/reviews/{run}-knowledge.md
constraints:
  - "Write only the changes `decisions.md` records as accepted; change nothing else."
  - "Never change `.claude/rules/constitution.md`, the `## Stated` section of `stack.md`, `ccpr.config.yml` or `.ccpr-custom/`."
  - "Commit by explicit path, one commit per file; never `git add -A` or `git add .`."
  - "Name repository files by repository-relative path."
  - "Before a commit message or the report is committed, check it for addresses, hostnames, ports, tokens and logins, and remove what you find."
---
Write the accepted changes, commit them and write the report. Performed by the orchestrator directly. The writes of this step, in order: the edits of `stack.md`, the edits of the other files, the rewritten stack blocks, one commit message per file (its body lists the entries), then the report. Before the first of them, replace each secret value and each piece of personal data in anything you write or put in a commit message by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.

1. Read `decisions.md` in `<scratch>/<run>-knowledge/`. If it is gone, stop and tell the human as step 1 of `propose` says. If it says `none proposed`, or accepts nothing, write no file and no commit, and go on to step 6.
2. For each target file, also each `MEMORY.md` whose block will be rewritten, check right before you write: `git ls-files --error-unmatch -- '<file>'` succeeds (otherwise skip it with the reason `not tracked by git`), `git status --porcelain -- <file>` prints nothing (no uncommitted change of the human's), and `git hash-object -- '<file>'` equals the hash `verdicts.md` recorded. Equal: every unit is where it was, so find each entry by its id and its live text, not by the recorded text. Different: compare entry by entry (for a block, the block as `check` read it: its bullets as `verdicts.md` records them, against the live block) and skip an entry whose text changed, or whose recorded text had something replaced (`replaced`), so it cannot be compared. Record each skip with its reason for the report.
3. Write the accepted changes, `stack.md` first. A `correct` replaces the entry with the proposed text, a `merge` puts the merged text at the first entry's place and removes the others, a `drop` removes the entry.
4. For each agent whose rewrite number the human accepted, rewrite the managed stack block in `.claude/agent-memory/<agent>/MEMORY.md` from the bullets under `### <agent>` in `stack.md` as written now, without the bullets `decisions.md` records as `left out`, exactly as the `apply` step of the `specialize` phase describes in its step 3: the markers, at most 40 lines including them, only the block replaced; a block the human decided to remove is removed with its markers. If the file does not exist, or has no marker, only one marker, a second pair, or the end marker before the begin marker, stop and ask the human; do not guess. Text outside the markers, including retro instincts, stays byte for byte as it was. If the new block is not the text recorded under `## Block texts`, or that text had something replaced, show it and ask again before writing. Never edit inside a block by hand.
5. Re-read each written file and show the human the result. Commit each changed file alone:
   - Entries contain backticks, `$` and quotes that a shell would run, so never put them into `-m "..."`. Write the message to `<scratch>/<run>-knowledge/message-<n>.txt` (the Write tool, or a heredoc with a quoted delimiter): the subject `docs: prune <file>` (for a file whose only change is a rewritten block, `docs: rewrite the stack block of <agent>`), a blank line, one line per entry (the verdict, the reason and the evidence path; for a block rewrite one line saying so). A `MEMORY.md` with accepted entry changes and a block rewrite gets one commit, subject `docs: prune <file>`.
   - For each dropped or merged instinct (a dated line under `## Instincts` or a dated rule line) end the message with a blank line and a last paragraph of only `Instinct-Revoked: <short description>` lines, one per instinct, in the form the `reflect` step of the `retro` phase gives. Run `git interpret-trailers --parse < <message file>` and check that it lists every one of those lines; if not, fix the message.
   - `git add -- '<file>'`, then search the message file as step 7 does the report and remove each hit, then `git commit -F <scratch>/<run>-knowledge/message-<n>.txt -- '<file>'`.
   Note each short hash (`git rev-parse --short HEAD`).
6. Write `.ccpr-docs/reviews/<run>-knowledge.md` (the run id is `ccpr status --json`'s `run` field), always with these sections, in this order, and `none` for a section without content:
   - `## Summary`: counts per file, verdict and kind; the lines and bytes of each `MEMORY.md` and rule file before and after.
   - `## Changes`: one block per verdict other than `keep`: the file, the verdict, the full text before, the full text after, the evidence, the human's decision and the commit (or why it was skipped), so that one decision can be restored by hand. Name the commit: the original text is `git show <commit>^:'<file>'`, because the text before in the report may have a replaced value.
   - `## Kept`: the counts, and the entries kept without evidence by short id.
   - `## Not checked`: files not present, files not tracked by git, other files in the agent-memory directories, blocks without `stack.md`.
   - `## Constitution`: stale rules, reported only.
   - `## Reported for later`: findings outside this review, contradictions with `## Stated`, and the other open runs that need `ccpr runs land`.
7. Search each commit message file (before its commit) and the report for addresses, hostnames, ports, tokens and logins. Remove each hit before the report is committed. Tell the human which runs need `ccpr runs land`.
