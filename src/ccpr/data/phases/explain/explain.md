---
id: explain
agent: orchestrator
---
Explain the requested code or concept. Performed by the orchestrator
directly -- this phase has no team and launches no subagent (the
core pack, whose agents do not modify project files, stays available).

1. Find out what the user wants to understand, and their current
   level -- ask if either is unclear rather than guessing.
2. Read the actual code or docs involved before explaining anything.
3. Explain top-down: the big picture first, then details, using small
   concrete examples pulled from the real codebase -- not invented
   snippets.
4. Check understanding with a question before moving on.
5. Offer deeper dives into specific parts the user might want more on.
6. Never edit files. If you notice something out of scope while
   reading (a bug, a risk, a stale doc), do not fix it -- file it to
   the inbox yourself and mention it to the user; there is no
   subagent here to do either job for you.
