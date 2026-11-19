---
id: apply
agent: orchestrator
inputs:
  - .ccpr-docs/project/stack.md
---
Put the confirmed rule drafts into the agents' project memory. Performed
by the orchestrator directly; the agents' definition files are never
touched.

1. Read `.ccpr-docs/project/stack.md`. If it holds the line "greenfield --
   no existing code" (with or without a `## Stated` section) and no
   `## Agent Rules`, tell the human there is nothing to apply yet, skip to
   step 6.

   In a run of the `p3-architecture` phase, first ask the human to confirm
   the stack in `.ccpr-docs/project/architecture.md` (its `## Stack` and the key
   decisions the drafts rest on). `apply` writes and commits before the
   phase's gate asks about the architecture as a whole, so it must not act
   on an unconfirmed stack: before it writes or commits anything the human
   has said yes. If the human changes the stack, `specialize/ask` and
   `specialize/facts` are repeated first.
2. Show the human each agent's draft from `## Agent Rules`, together with
   the facts or stated points it rests on. Anything marked `verify` is
   shown as such; ask the human to confirm or drop it. Ask for confirmation per agent or for all at
   once. An agent whose draft says `nothing stack-specific for this agent`
   is skipped. A declined draft is written nowhere: an existing block of
   that agent stays as it is.
3. For each confirmed draft, write the block into
   `.claude/agent-memory/<agent>/MEMORY.md` (Write/Edit, main session). The
   block is delimited and at most 40 lines including the markers:

   ```
   <!-- ccpr:stack:begin -->
   ## Stack rules (managed by ccpr specialize, replaced on re-run)
   - <rule>
   <!-- ccpr:stack:end -->
   ```

   Read the file before writing, then:

   - No `MEMORY.md` yet: create it with the block.
   - A file with exactly one begin marker followed by one end marker:
     replace exactly that block, where it is. If an agent added text above
     it, the block stays where it is; it is not moved to the top.
   - No marker at all: insert the block at the top of the file, followed
     by a blank line.
   - Anything else (only one of the two markers, a second pair, the end
     marker before the begin marker): stop and ask the human, do not guess
     where the block ends.
   - A declined draft: an existing block is left untouched, as is a file
     without one.

   Everything outside the markers, written by an agent or by a retro,
   stays byte for byte as it was. The block goes at the top because only the
   first 200 lines / 25 KB of the file are loaded. If a draft is longer than
   40 lines, shorten it with the human before writing.
4. Re-read each written file and show the human the result.
5. Do not write anything else under `.claude/agent-memory/`.
6. In a run of the `p3-architecture` phase, commit the memory files that were
   written, by explicit path, never `git add -A` or `git add .`
   (`.ccpr-docs/project/stack.md` is committed by
   `ccpr step done specialize/facts`, not by you):
   - `git add -- .claude/agent-memory/<agent>/MEMORY.md`
   - `git commit -m "docs: give the agents stack rules" -- .claude/agent-memory/<agent>/MEMORY.md`

   with one `.claude/agent-memory/<agent>/MEMORY.md` per confirmed agent;
   if none was written, there is nothing to commit.

   In a run of `project-setup`, do not commit them: the `commit` step of the
   `setup` phase commits `.claude/agent-memory` with the setup.
7. In a run of the `p3-architecture` phase, show `git status --short` as
   evidence: none of these paths may be listed any more. In a setup run they
   stay listed until the `commit` step.
