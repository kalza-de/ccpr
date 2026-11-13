---
id: landing
title: Landing
tags:
  - landing
team:
  - senior-developer
inputs: []
outputs: []
steps:
  - land
exit:
  - type: landed
  - type: review
    by: code-reviewer
    check: >-
      the merge commits that the run branch has and the integration branch
      lacks resolve their conflicts correctly and add nothing else; a landing
      without a conflict passes
    fresh: true
---
# Landing phase

For a run that builds in a worktree; a run without one passes this phase with
nothing to land. Before the definition of done, the
integration branch is merged into the run branch inside the worktree, so the
definition of done tests the combined result and the merge of the run branch
into the integration branch when the run closes has no conflict. The
integration branch is the branch checked out in the main checkout.

`ccpr runs land` does the merge. `senior-developer` resolves a conflict in the
worktree, and `code-reviewer` judges only that resolution.

## The `unchanged` check in this phase

The phase has a team, so it gets the default `unchanged` check. In the worktree
a protected path that the merge brought in from the integration branch does not
fail it, because that change is the integration branch's own. An edit to a
protected path in the main checkout still fails it, and so does an edit in the
worktree that differs from the integration branch.
