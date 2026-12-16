---
id: check
agent: code-reviewer
model: opus
constraints:
  - "You do not write files, by instruction: return the verdicts as your result."
  - "Begin your result with what you read: the unit files, evidence files and project files you opened."
  - "A verdict is one of `keep`, `keep, no evidence either way`, `correct`, `merge` or `drop`, and names its evidence or says what was searched; age and an old incident are never evidence."
  - "A quote is copied character for character from one line, with its `path:line`."
---
Orchestrator, before delegating this step. Performed by the orchestrator directly. The phase is read-only: everything this step writes goes to the directory `<scratch>/<run>-knowledge/` outside the project, where `<run>` is `ccpr status --json`'s `run` field and `<scratch>` is the session's scratch directory, or the system temporary directory when there is none. The writes, in order: the copy of the package's data, the unit files with their evidence, then `verdicts.md`. Before the first of them, replace each secret value and each piece of personal data in anything you write by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind. The step shows the human nothing but a stop.

1. Stop and tell the human if no human can answer in this session: the scratch files do not survive into a new session, and the next step needs the human's answers.
2. Create the directory. Take the `check` document path from `ccpr next --json` (`documents`); the package's data directory is the directory that holds `phases/`. Copy it with `cp -R` to `<dir>/package/`, so the reviewers can read the installed texts.
3. List the files: `.ccpr-docs/project/stack.md`, `find .claude/rules -name '*.md' -type f` (rule files also lie in subdirectories, which Claude Code loads), `find .claude/agent-memory -name MEMORY.md` (an unmatched glob aborts in zsh). A file or directory that does not exist is recorded as not present, and the step goes on. A symlinked rule file is listed as not checked too. A file that `git ls-files --error-unmatch -- '<file>'` does not accept (untracked or ignored) is listed as not checked with the reason `not tracked by git`: its changes could not be committed. Other files in the agent-memory directories are only listed as not checked. For each file that is read, record in `verdicts.md` its content hash from `git hash-object -- '<file>'`, taken now.
4. Split each file into units as the manifest defines them and write one unit file per batch to the directory: at most 15 units, one file per batch (a large file takes several). Give each unit an id from the file's short name and its number, for example `rules/<name>:3` (a file in a subdirectory: `rules/<subdir>/<name>:3`), `memory/<agent>:5`, `stack:12`. Mark units of `## Stated`, of the constitution and `human-judged` candidates. Pair each bullet of a `<!-- ccpr:stack:begin -->` block with its twin under `## Agent Rules` in `stack.md`; a bullet on one side only is a pair with nothing on the other. Without `stack.md` the blocks are listed as not checked.
5. Write the evidence under each unit, from what the unit names:
   - An item id: its state from `ccpr item list --json`. If that fails (no work-item provider), write `no tracker` once: such ids are no evidence.
   - A repository path: `test -e <path>` and its last commits with `git log -n 5 --format='%h %s' -- <path>`.
   - A `ccpr` command: the first line of `ccpr <command> --help`. The command exists when that line starts with `usage: ccpr <command>`; for a subcommand its name also stands in that usage text. Any other first line (the generic `usage: ccpr [-h]`) means the command does not exist. A flag is not checked; say so.
   - At the top of every file: `ccpr --version`, the `ccpr_version` of `ccpr.config.yml` if set, and the lines and bytes of the file.
6. Start one `code-reviewer` per batch, all in parallel. Brief each with the project root, its unit file, the path of `<dir>/package/`, the sections `## The unit` and `## Verdicts` of this phase's manifest in full (`<dir>/package/phases/knowledge-check/manifest.md`) and the wording of the constraints above. If the unit files are gone when you need them again, stop and tell the human as step 1 of `propose` says.

Agent, check every unit of your batch against the current code:

1. Read the unit file, then the code, tests, installed texts and documents the unit names, and decide each condition of the entry from what is there.
2. A `drop` covers every condition of the entry with one of the three kinds of evidence of the manifest; if one condition is not covered, shorten with `correct`. Entries that only repeat each other are a `drop` of one with the quote of the other, or a `merge` within one file.
3. Where the code cannot settle an entry (a decision, a wish), the verdict is `keep, no evidence either way` with what you searched, marked `human-judged`.
4. For a `correct`, give the current value, its source `path:line` and the proposed text; point to the file that owns a value instead of copying it.
5. Return one block per unit: id, verdict, evidence, proposed text; for a pair that differs, also both texts as `drift`. Report a contradiction in `## Stated` or in the constitution, and anything outside this review, as a finding, whatever the verdict.

Orchestrator, once the results come back:

1. Compare the returned ids with the ids sent. A unit with no verdict gets one re-check by a new `code-reviewer`; if that gives none either, record it as `keep, no evidence either way` with the reason `no verdict after a re-check`.
2. Verify yourself every `correct`, `merge` and `drop`. Search each quote in the file it names with `grep -nF -- '<quote>' <file>` (a single quote inside it written `'\''`; a quote of more than one line is not accepted, since `grep -F` matches either line of it), and read each item id with `ccpr item show <id>`. A verdict whose quote or id does not verify, or whose `drop` leaves a condition uncovered, becomes `keep, no evidence either way` with the reason it failed.
3. Check each `drop` that rests on `repeated by` an entry of this project (a rule or a `MEMORY.md` entry): that text must reach the same reader (the manifest's rule), and that entry must itself stay with the quoted text, meaning its verdict is `keep` in either form, or `correct` or `merge` with a proposed text that still holds the quote. Go through them one at a time; a drop turned into a keep counts as kept for the next. A drop whose quoted entry is itself dropped, merged away or shortened becomes `keep, no evidence either way` with that reason, because batches run in parallel and two entries may each rest on the other.
4. Record each verdict in `<dir>/verdicts.md`, one row per unit: id, file, verdict, evidence, the unit's text and the proposed text. Mark each unit whose recorded text had something replaced as `replaced`. Record findings and each `drift` there too, and for a `drop` on an entry of this project the id of the entry it relies on; the report lists the findings.
