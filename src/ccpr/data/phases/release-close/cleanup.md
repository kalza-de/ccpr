---
id: cleanup
agent: orchestrator
constraints:
  - "Run `ccpr cleanup --remove` in the main session without asking the human; a subagent does not run it."
  - "On exit 1 tell the human the message and do not work around it (no hand-made `git rm`, no other command in its place)."
  - "Never push: the cleanup commit is local, the human pushes it with the other release commits."
---
Remove the files of closed runs and closed inbox entries. Performed by the
orchestrator directly, after the milestone is marked released. Git keeps every
removed file, and the commit can be undone with `git revert`.

1. Run `ccpr cleanup --remove`. It makes one commit of its own. Do not ask the
   human first.
2. Tell the human what it printed:
   - how many run files, report files and inbox entries went, and the commit
     (`nothing to remove` is a normal result: say so and go on);
   - each file under `stays, for a reason`, with its reason, and how many files
     of `.ccpr-state/inbox/rejected/` stay (findings ccpr could not accept, so
     nobody has decided them);
   - the open runs, if the output names any. They may need `ccpr runs land`, or
     a repeated review (see the output's last notice).
3. Say that the commit is local and ccpr never pushes. The files of this release
   run stay until the next cleanup, because the run is still open.
4. If the command exits 1, nothing was removed, unless its message says the files
   are deleted on disk but not committed. Tell the human its message and
   go on: the release is already out, so the cleanup does not block closing the
   run, and the failure is reported, not hidden. The human can run
   `ccpr cleanup` later.
5. Run `ccpr step done cleanup`.
