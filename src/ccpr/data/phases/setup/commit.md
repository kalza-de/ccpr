---
id: commit
agent: orchestrator
---
Commit the setup, so a teammate who pulls gets the setup and not just a
closed run. Performed by the orchestrator directly.

Everything the earlier steps and `ccpr init` created is a tracked
project file. Nothing has committed it yet.

1. Run `git status --short` and show it to the human. Name each setup
   path that appears in it, with the reason it is tracked:
   - `ccpr.config.yml`: the project's configuration.
   - `.claude/settings.json`: wires the ccpr hooks into Claude Code.
     The agent copies in `.claude/agents/` are ignored on purpose and
     are not committed.
   - `.gitignore`: carries the managed block that ignores those agent
     copies.
   - `.ccpr-custom`: the project's own recipes, phases, regulatory packs and
     agents, tracked in the repository. The copies of its agents in
     `.claude/agents/` stay ignored like the package's.
   - `.claude/agent-memory`: the agents' project memory, tracked project
     content (never ignored). In a setup run `specialize/apply` writes the
     stack rules there and does not commit them, so this commit includes it
     whenever something under it is uncommitted.
   - `.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md`: the
     engine commits each one when its step finishes (`ccpr step done
     specialize/facts`, `ccpr step done constitution`), in its own commit.
     They are not part of the setup commit; do not commit them.
   - `.ccpr-state`: tracked too, it holds the run files, work items,
     sprints, inbox and the `.gitkeep` placeholders. The engine commits
     every write of it itself, at once; that is not your job.
2. Ask the human to confirm the list. Anything else in the status (the
   human's own changes; the answers scratch file of `write` lives
   outside the repo and does not show up) is not
   setup: leave it out and do not commit it.
3. Once confirmed, commit only the setup paths that appear in the
   status, by explicit path, never `git add -A` or `git add .`:
   - `git add -- <paths>`
   - `git commit -m "chore: set up ccpr" -- <paths>`

   with `<paths>` drawn from `ccpr.config.yml`,
   `.claude/settings.json`, `.gitignore`, `.ccpr-custom`,
   `.claude/agent-memory`. A path that is not in the status is left out.
4. Do not commit anything under `.ccpr-state`: nothing under it needs your
   commit, the engine has already committed everything it wrote.
5. Run `git status --short` again and show it to the human as
   evidence. None of the setup paths of step 3 may be listed any more,
   and nothing under `.ccpr-state/` should be listed either: the engine
   commits each of its writes at once. If something there is listed,
   say so; do not commit it.
6. If a setup path is still listed, fix that before the recipe is
   judged. The human's confirmation of this output is the last
   criterion of the definition of done, see the `project-setup` recipe.
