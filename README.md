<p align="left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/ccpr-wordmark-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/logo/ccpr-wordmark-light.png">
    <img alt="ccpr, Claude Code project runner" src="docs/logo/ccpr-wordmark-light.png" width="440">
  </picture>
</p>

<p>
  <img src="docs/logo/badge-license.svg" alt="license: MIT" height="20">
  <img src="docs/logo/badge-python.svg" alt="python: &gt;= 3.12" height="20">
  <img src="docs/logo/badge-platform.svg" alt="platform: macOS | Linux" height="20">
  <img src="docs/logo/badge-requires.svg" alt="requires: Claude Code" height="20">
  <img src="docs/logo/badge-status.svg" alt="status: pre-1.0" height="20">
</p>

# ccpr

ccpr makes Claude Code follow a fixed process instead of improvising.

It is for developers and small teams who let Claude Code build or change real projects and want a reviewed, repeatable process.

Pre-1.0: command output and file formats can still change between releases. `software-project` runs from discovery through QA; shipping is the separate `release` recipe, and operations after a release are not built.

You talk to Claude in natural language; a small `ccpr` CLI exists for setup and as an escape hatch. Documentation: the [handbook](docs/handbook/README.md) (storage, commands, one guide per recipe), the [concept](docs/concept.md) and the [design decisions](docs/adr/README.md).

## Why ccpr

You let Claude Code work on a project that someone has to maintain. Your
`CLAUDE.md` says: test first, get a review, stay in scope. Most of the time
that is what happens. When it is not, you find out in the diff, or later. The
session that wrote the code is also the one that says it is fine. And a few
sessions in, it is hard to tell where a job stands and what was checked and
decided.

`CLAUDE.md`, rules and skills tell Claude what you want. ccpr builds on Claude
Code's own rules, hooks and permission rules and adds three things:

- **An order.** A recipe lists the phases; the engine computes the next step
  from the recipe and the run file, not from the conversation.
- **Gates.** A phase ends only when its criteria hold, for example: a command
  passes, a file exists, an agent that did not do the work has reviewed it,
  or you confirm.
- **A record.** The run state, every gate result and every decision you were
  asked for are committed with your project.

The process is yours: the shipped recipes are a starting point, and a project
adds its own recipes, phases, regulatory packs and agents. More in the [concept](docs/concept.md).

## Getting started

1. Install ccpr (see [Install](#install)).
2. Run `ccpr init` in your project (it needs a git repository).
3. Start `claude` in the project and run the `project-setup` recipe; the orchestrator offers it when there is no `ccpr.config.yml`. `ccpr start` opens `claude` with the orchestrator greeting first. Then pick a recipe for your job.

## Requirements

- macOS or Linux; Windows is not supported
- Claude Code (the `claude` CLI), which runs the sessions and hooks ccpr drives
- Python >= 3.12
- PyYAML and packaging (declared in `pyproject.toml`, installed with the package)
- git
- A run starts several subagents and review judges, so it uses noticeably more tokens than a plain Claude Code session; the subagents run on Sonnet, the orchestrator on your session's model.

## Install

One install per machine, from the `stable` branch, which always points at the latest release (a concrete tag works too, `@<tag>`):

```sh
uv tool install "git+https://github.com/kalza-de/ccpr@stable"
ccpr --version
```

Then run `ccpr init` in each project and in each clone of it. It is technical setup only and safe to run again, see [`ccpr init`](docs/handbook/commands.md#ccpr-init).

The installed `ccpr` must be on the `PATH` of every Claude Code launch, because the hooks that `init` registers call `ccpr hook <name>`. If `uv` put it somewhere your launcher does not see, run `uv tool update-shell` and start a new shell.

The public state before 0.4 is kept in the branch `legacy` of the public repository `https://github.com/kalza-de/ccpr`.

### Update

Run `uv tool upgrade ccpr`, then `ccpr init` and, as a human, `ccpr config pin-version`. If you installed a concrete tag, install the new tag with the same `uv tool install` command instead. What happens to open runs: [Updating ccpr](docs/handbook/commands.md#updating-ccpr).

## How it works

- **Run.** One pass through a recipe. Its whole state is one file under `.ccpr-state/runs/`, written only by the engine and committed with the project, so git history is the audit trail.
- **Recipe.** An ordered list of phases for one kind of job. The orchestrator (the main Claude session) works through it; the engine tells it the next action.
- **Phase.** A unit of work with its own team of subagents, steps, expected documents and an exit gate. A phase can repeat, for example once per sprint.
- **Gate.** The check at the end of a phase, and the definition of done at the end of a run. A gate lists criteria (a command that must pass, a file that must exist, a review by another agent, a confirmation by the human) and passes only when all hold. After three failures the human decides: retry, pass with conditions, or abort.
- **Guards.** One hook blocks a subagent outside the phase's team. Permission rules deny edits to the run files, `.claude/settings.json`, `.claude/settings.local.json` and `ccpr.config.yml`, and ask before a decision only the human takes (a gate decision, abandoning a run, confirming a manual criterion). In a phase with subagents the gate checks that `.ccpr-custom/`, `ccpr.config.yml` and `.claude/rules/constitution.md` stay unchanged. These are guard rails against mistakes, not a sandbox against a hostile agent, see [protection](docs/handbook/storage.md#protection).

You rarely type `ccpr` commands yourself: the orchestrator drives the engine. The terminal is for when a run is stuck, for debugging and for headless use. Reference: [commands](docs/handbook/commands.md).

## Project constitution

The rules a project decides on top of the law live in `.claude/rules/constitution.md`: a `## Must` section that is never broken and a `## Should` section of advice. The orchestrator and every subagent read it, and review criteria check that no Must rule is broken. The human decides, the orchestrator writes it in the `constitution` step of `project-setup` ([details](docs/handbook/recipes/project-setup.md#the-constitution-step)).

## Recipes

Each recipe has a guide that walks through the flow and what you decide when.

- **`project-setup`**: configure `ccpr.config.yml`, the stack notes and the project constitution with you. [Guide](docs/handbook/recipes/project-setup.md).
- **`software-project`**: from discovery to a finished epic. [Guide](docs/handbook/recipes/software-project.md).
- **`release`**: ship one milestone: prepare, deploy, mark it released. [Guide](docs/handbook/recipes/release.md).
- **`change`**: build one planned story or task test-first: plan, build, review, retro. [Guide](docs/handbook/recipes/change.md).
- **`bugfix`**: fix one known bug test-first: triage, fix, review, retro. [Guide](docs/handbook/recipes/bugfix.md).
- **`backlog-review`**: check every open work item against the code and close the clear ones. [Guide](docs/handbook/recipes/backlog-review.md).
- **`knowledge-review`**: check the rules, agent memory and stack document against the code and prune what no longer holds. [Guide](docs/handbook/recipes/knowledge-review.md).
- **`inbox-triage`**: work off the findings agents filed in the inbox. [Guide](docs/handbook/recipes/inbox-triage.md).
- **`tutor`**: explain code or concepts, read-only. [Guide](docs/handbook/recipes/tutor.md).

## Phases

Phases, including those shared by several recipes such as `holistic-review` and `retro`, and the notes for writing your own recipe or phase are in [Phases and recipe authoring](docs/handbook/phases.md); `ccpr check` validates your own recipes, see [Authoring recipes](docs/handbook/phases.md#authoring-recipes).

## Configuration

`ccpr.config.yml` holds the project's settings: work-item provider, the commands the gates run, recipe sources and regulatory packs. Do not write it by hand: run the `project-setup` recipe, which drives `ccpr config` ([reference](docs/handbook/commands.md#configuration-ccpr-config)).

Work items live either in YouTrack (`youtrack`, the token sits in a user-local credentials file) or as Markdown files in the repository under `.ccpr-state/workitems/` (`files`), so no tracker is required. The file never holds a secret, see [credentials and security](docs/handbook/storage.md#credentials-and-security).

## License

MIT, see [LICENSE](LICENSE).

## Contributing

How to propose a change, development setup and tests: [CONTRIBUTING.md](CONTRIBUTING.md).
