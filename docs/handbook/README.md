# ccpr handbook

The handbook is the human-facing manual for ccpr: how to set it up, what each
recipe does, what the commands do and where things live. It describes the
current behaviour of the code. For the short pitch and the install line, see
the [repository README](../../README.md); for why ccpr is built this way,
see the [concept](../concept.md).

## Start here

Three steps for a new project:

1. **Install.** Install the package once per machine
   (`uv tool install "git+https://github.com/kalza-de/ccpr@stable"`; a
   concrete tag `@<tag>` works too; check with `ccpr --version`), then run
   `ccpr init` in each project and clone. The installed `ccpr` must be on the
   `PATH` of every Claude Code launch. See
   "Install" in the [repository README](../../README.md#install) and
   [`ccpr init`](commands.md#ccpr-init). Coming from the submodule: the
   [migration](commands.md#migrating-from-the-submodule-installation).
2. **Configure.** Start a run of the `project-setup` recipe. It writes
   `ccpr.config.yml`, records the stack and writes the project's rules with
   you: [project-setup](recipes/project-setup.md).
3. **Work.** Pick the recipe that fits the job:
   - a whole project, from discovery to a finished epic:
     [software-project](recipes/software-project.md)
   - one known bug: [bugfix](recipes/bugfix.md)
   - one planned story or task: [change](recipes/change.md)
   - understand code or a concept without changing anything:
     [tutor](recipes/tutor.md)

## Pages

| Page | Question it answers |
| --- | --- |
| [storage](storage.md) | Where do files live, who writes and commits them, what protects them, and what do I do on a merge conflict? |
| [commands](commands.md) | Which `ccpr` command does what, which flags and exit codes does it have, and who may run it? |
| [ending a run](ending-a-run.md) | What happens when a run is interrupted, how does a run end or get abandoned, and which message needs which repair? |
| [handover](handover.md) | How do I hand a run over to another clone, and what happens to the remote branch afterwards? |
| [phases](phases.md) | Which phases can any recipe reuse, and what must I know to write my own recipe or phase? |

### Recipe guides

| Page | Question it answers |
| --- | --- |
| [tutor](recipes/tutor.md) | How do I have code or a concept explained without changing the project? |
| [backlog-review](recipes/backlog-review.md) | How do I check the open work items against the code, close the clear ones and decide the rest? |
| [bugfix](recipes/bugfix.md) | How do I fix one known bug test-first, with review? |
| [change](recipes/change.md) | How do I build one planned story or task test-first, with a plan I agree and a review? |
| [inbox-triage](recipes/inbox-triage.md) | How do I work off the findings agents filed in the inbox? |
| [knowledge-review](recipes/knowledge-review.md) | How do I check the rules, agent memory and stack document against the code and prune what no longer holds? |
| [project-setup](recipes/project-setup.md) | How do I configure ccpr for my project, and how do I reconfigure it later? |
| [release](recipes/release.md) | How do I ship a finished milestone: prepare, deploy, mark it released? |
| [software-project](recipes/software-project.md) | How does a whole project run from discovery to a finished epic, and what do I decide when? |

## Design decisions

Why ccpr is built the way it is: the [ADR index](../adr/README.md).
