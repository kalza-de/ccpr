---
id: project-setup
version: 1
title: Project Setup
summary: Set up a project's ccpr.config.yml with the human -- detect, ask, write, check, specialize, commit.
work_item:
  mode: none
phases:
  - use: setup
    team:
      - system-architekt
dod:
  - type: artifact
    path: ccpr.config.yml
    check: "ccpr.config.yml exists on disk"
  - type: manual
    check: >-
      `ccpr config show` and a full (non-quick) `ccpr init` self-test
      were run and are green -- no failing checks, the configured
      work-item provider is actually reachable, no silent fallback to
      a different provider.
  - type: manual
    check: "The human confirmed the printed configuration summary matches what they want."
  - type: manual
    check: >-
      The setup is committed: the human confirmed from the pasted
      `git status --short` output that none of
      `ccpr.config.yml`, `.claude/settings.json`, `.gitignore` or
      `.ccpr-custom` is listed as untracked or modified. Entries under
      `.ccpr-state/` are expected and do not count.
  - type: manual
    check: >-
      The stack step is settled: `.ccpr-docs/project/stack.md` is committed and
      either records a greenfield project, or the human confirmed or
      declined each agent's rule draft and every confirmed one is in
      `.claude/agent-memory/<agent>/MEMORY.md`, committed, with none of
      these paths listed in the pasted `git status --short`.
  - type: artifact
    path: .claude/rules/constitution.md
    sections:
      - Must
      - Should
---
# Project Setup recipe

Technical install (`ccpr init`) never asks a project any questions --
that is deliberate, so it stays safe to run on every clone and in CI.
This recipe is where the orchestrator actually configures the
project *with* the human: detect what it can on its own, ask only what
it can't, write `ccpr.config.yml` through `ccpr config write` (never
by hand), then verify the result. A second run against a project that
already has a config is a **reconfigure**, not a fresh write -- the
`write` step always shows a diff first.

It also works **headless**: every step's actual work happens through
`ccpr config detect`/`write`/`show`, the same commands a CI job or a
future hosted service can call directly with its own `--answers` file,
without a Claude Code session in the loop at all.

## Phases

One phase, nine ordered steps. The orchestrator does all of it
directly, same shape as the `tutor` recipe's single `explain` phase,
except `specialize/facts`, which the `system-architekt` runs:

1. **detect** -- `ccpr config detect`: local, network-free facts
   (languages, git host guess, greenfield-ness, suggested test/lint
   commands). While `config detect` reports `config_issues`, the run stops
   before `ask`.
2. **ask** -- the human is asked only what detection couldn't
   determine (project type, work-item provider, companion level,
   regulatory, ...). See the `ask` step of the `setup` phase for the exact list and
   the companion-level/plan-mode note. It asks in four parts: one selection round,
   for `youtrack` one free-text block and then only the mapping gaps, and one
   closing summary confirmed once.
3. **write** -- for `youtrack` the orchestrator first files the credentials
   with `ccpr config credentials --answers <file>` (a `--dry-run` first, a
   question only for a `rebinding:` line or the unencrypted-token warning)
   and proposes the maps with `ccpr config propose-mappings --answers <file>`;
   then one `ccpr config write --answers <file> --dry-run` shows the diff in
   the closing summary, and once the human confirmed that summary (once, not
   per write) exactly one real `ccpr config write` follows. The orchestrator
   deletes the answers file afterwards.
4. **check** -- `ccpr config show` plus a full `ccpr init` self-test,
   and the human's confirmation of the summary.
5. **specialize/ask** -- the orchestrator shows the human seven fixed points
   about the stack (languages, frameworks, storage, tooling, build and
   hosting, conventions, legacy versus target) in one round, prefilled with
   what detection found. The human confirms or corrects; "don't know" is
   valid. The answers become the `## Stated` section of
   `.ccpr-docs/project/stack.md`. Headless, nothing is asked.
6. **specialize/facts** -- the `system-architekt` reads the code
   (dependency manifests, language-version files, build/CI/linter
   configuration) and writes `.ccpr-docs/project/stack.md`: the facts with their
   source paths and a draft of stack rules per agent. The stated section is kept and a contradiction with it is marked. A
   project with no code and nothing stated gets one greenfield line and
   nothing else; one with stated answers gets rules marked as planned.
7. **specialize/apply** -- the orchestrator shows the drafts, and the
   confirmed ones are written into the agents' own project memory
   (`.claude/agent-memory/<agent>/MEMORY.md`, between markers); in this
   recipe the step does not commit them, the `commit` step does.
   `.ccpr-docs/project/stack.md` was committed by `specialize/facts`. Shared
   with `p3-architecture`, where the step commits the memory files itself,
   see the manifest of the `specialize` phase.
8. **constitution** -- the orchestrator derives candidate rules from what
   exists (code, `.ccpr-docs/project/stack.md`, ADRs), takes the public-repo answer from `ask`, asks one optional extras question, and on a re-run proposes dropping rules that repeat the baseline, the human confirms each
   rule one by one, and `.claude/rules/constitution.md` is written and
   committed. A re-run revises it: ids stay, removed rules are deleted and
   their ids never reused. See the `constitution` step of the `setup` phase.
9. **commit** -- the setup paths (`ccpr.config.yml`, `.claude/settings.json`,
   `.gitignore`, `.ccpr-custom` and `.claude/agent-memory`) are committed by
   explicit path after the human confirmed them, as one `chore: set up ccpr`.
   `.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md` are
   committed by the engine when their steps finish, not here.
   `git status --short` is shown as
   evidence. See the `commit` step of the `setup` phase.

The phase's own `exit` criteria are empty; every real check lives in
this recipe's `dod` above, evaluated once after the single phase's
(trivial) gate passes -- the same "criteria live at the DoD, not the
phase" shape `tutor`/`explain` already uses.

## Definition of done, and why it's shaped this way

Six criteria, deliberately not one `command` criterion running
something like `ccpr check ccpr.config.yml`: a `command` criterion's
`run` name must already exist in the config's own `commands` mapping
(`ccpr.config.yml`'s `commands: {name: shell command}`) -- using it
here would mean the config being *created* must already declare a
command that re-validates itself, which is circular and fragile the
moment a project's own `commands` mapping doesn't happen to include
ccpr's own tooling. Instead:

- The `artifact` criterion (machine-checked) only confirms the file
  exists -- schema validity itself is already guaranteed at write time
  (`ccpr config write` refuses to write an invalid merged config), so this criterion isn't
  duplicating that check, just recording that the write actually
  happened.
- One `manual` criterion covers the two things that need an actual
  command run and a human/orchestrator judgement, not just a file
  check: `ccpr config show` printing sane content, and the init
  self-test being green (including, unlike the quick session-start
  checks, that a configured work-item provider is actually reachable).
- A second, separate `manual` criterion is the human's own sign-off on
  the summary -- kept apart from the technical check above so a gate
  history distinguishes "the tooling says it's fine" from "the human
  actually looked at it and agrees".
- A third `manual` criterion, appended last so the ids of the others
  stay put, is that the setup is committed. No criterion type checks
  "is committed", so the human confirms it from the pasted
  `git status --short`. The list is the setup paths only, not "a clean
  status": the human's own changes may be in it. Nothing under
  `.ccpr-state/` is, because the engine commits each of its writes at once.

- A fourth `manual` criterion, again appended so the others keep their
  ids, is that the stack step is settled: `.ccpr-docs/project/stack.md` is
  committed and either says greenfield or the human decided on each
  agent's draft. It is `manual` because whether a rule belongs in an
  agent's memory is the human's call, and a file check could not tell a
  confirmed block from a stale one.

- A fifth criterion, appended last for the same reason, is an `artifact`:
  `.claude/rules/constitution.md` exists and has both headings, `Must` and
  `Should`. Unlike the stack step, a file check is right here: a human who
  legitimately chooses no rules ends with the same file, both headings and
  nothing under them, so "decided: none" and "never asked" differ on disk,
  and the check never forces an invented rule. Whether each rule was
  confirmed is the step's job, and `ccpr step done constitution` commits it; no extra `manual` criterion
  repeats that.

The self-test criterion is `manual` although it states a machine fact:
no criterion type can run `ccpr init`, and `command` only runs names
from the project's own config.

## Rules

- **Never hand-write `ccpr.config.yml`.** Every step that touches it
  goes through `ccpr config detect`/`write`/`show` -- the orchestrator
  never constructs or edits the YAML itself.
- **Never write a raw token into the config, the credentials file, or
  this conversation.** Only `token_env` (an environment variable name)
  or `token_file` (a path) are ever recorded; both
  `ccpr.schema.config.SetupAnswers` and the credentials file's own
  schema reject a literal `token` field outright.
- **A youtrack token source never goes into `ccpr.config.yml`.** Since
  IC-45, `ccpr.config.yml`'s `youtrack` block carries `instance`,
  `project`, the maps, `milestone_mode`, `milestone_field` and `sprint_field`, never a token
  source -- a `token_env`/`token_file` there is rejected
  hard, with no compatibility shim. The token source instead goes to
  the answers file's `youtrack_credentials` field; `ccpr config write`
  sends it to the user-local credentials file (`ccpr.credentials`,
  `~/.config/ccpr/credentials.yml` by default), under the `instance` name
  together with the `base_url` the answers give, and reports where that
  file lives. A `base_url` in the `youtrack` block is refused, so the
  committed config never names the tracker host.
  `ccpr.config.yml` is versioned and reviewed like code -- whoever can
  edit it can also change `.ccpr-custom/` and `.claude/` (settings, hooks,
  rules), so it must never be able to name an arbitrary secret and host
  pair on its own.
- **A reconfigure always shows a diff before writing.** `write`'s
  `--dry-run` pass is not optional -- see the `write` step of the `setup` phase.
- **One subagent, once.** Same as `tutor` otherwise: the orchestrator does
  the detecting, asking, writing and checking itself. Only
  `specialize/facts` is the `system-architekt`'s, and it writes nothing but
  `.ccpr-docs/project/stack.md`.
- **The constitution holds only what the human confirmed.** The orchestrator
  proposes, never decides; a legal regime goes to `regulatory:` in
  `ccpr.config.yml`, not into a rule.
