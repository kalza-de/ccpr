---
id: land
agent: orchestrator
constraints:
  - "A conflict is resolved only in the run's worktree, with `git -C <worktree> ...`; the main checkout and the run's state files (`.ccpr-state/`) are never written for it."
  - "In the worktree stage by explicit path (`git -C <worktree> add <paths>`), never `git add -A` or `git add .`."
---
Run `ccpr status --json` for `run` and `worktree`, then `ccpr runs land --json`.
It merges the integration branch, the branch checked out in the main checkout,
into the run branch inside the worktree when the integration branch has a change
outside `.ccpr-state/` that the run branch lacks. The session stays in the main
checkout.

1. Exit `0`: nothing is left to resolve. `merged` says whether the command made
   a merge commit, and `merge_commit` names it.
   A run without a worktree (one started before its recipe set
   `worktree: true`) has nothing to land: the command exits `0` with `merged`
   false and `worktree` null, `exit[0]` passes, and in 4 there is no worktree,
   so tell the judge that there are no merge commits.
2. Exit `1` and an output that lists `conflicts`: the merge is left open in the
   worktree. Brief `senior-developer` with the worktree path and the files, to
   resolve them there: edit only the conflicting files, run
   `git -C <worktree> add <files>`, then `git -C <worktree> commit --no-edit`.
   Run `ccpr runs land --json` again and repeat until it exits `0`.
3. Exit `1` and no output on stdout: a refusal. Its message on stderr names the
   cause and the way out; tell the human and do not work around it. A protected
   path in the branch diff is the human's to decide.
4. Collect the evidence for the `code-reviewer` judge, which has no shell. List
   the merge commits that the run branch has and the integration branch lacks
   with
   `git -C <worktree> log --merges --format=%H refs/heads/<integration branch>..HEAD`;
   for each hand over its message and `git -C <worktree> show --remerge-diff <sha>`.
   An empty `--remerge-diff` means the merge resolved no conflict. If the list is
   empty, say so; a landing without a conflict passes.
5. Run `ccpr step done land`, then `ccpr gate` with the judge's verdict as
   `--judge exit[1]=pass` or `--judge exit[1]=fail:<note>`. If `exit[0]` fails
   because the integration branch moved again, run `ccpr runs land --json` again
   and then the gate.
