"""Criterion schema: a tagged union on `type`, shared by recipes
(`dod`) and phase manifests (`exit`).
"""

from dataclasses import dataclass
from typing import Literal


@dataclass
class ArtifactCriterion:
    """Checks that an expected artifact (file/section) exists.

    `path` may reference the current run via the placeholders `{run}`,
    `{phase}` and `{iteration}` -- e.g. `.ccpr-docs/reviews/{run}-{phase}-{iteration}.md`
    for an artifact produced fresh each time a phase/iteration runs.
    `ccpr.engine.gate` substitutes them with the run's actual values
    before resolving the path; nothing else in ccpr expands them, so a
    literal `{run}` in a path checked outside a gate (e.g. `ccpr check`)
    is not an error, just not a real file.
    """

    type: Literal["artifact"]  # discriminator for the criteria union
    path: str | None = None  # path to the expected artifact; see placeholders above
    sections: list[str] | None = None  # required section headings inside it
    check: str | None = None  # free-form description of what "satisfied" means
    # If true, the artifact's frontmatter must carry a `reviewed_head`
    # equal to the project's current HEAD sha, or to an ancestor of it when
    # only `.ccpr-state/` and the artifact itself changed since, so an
    # artifact written for an earlier commit stops satisfying the criterion
    # once other files changed. Requires `path`.
    fresh_head: bool = False

    def validate(self):
        errors = []
        if self.path is None and self.check is None:
            errors.append("at least one of 'path' or 'check' is required")
        if self.fresh_head and self.path is None:
            errors.append("fresh_head: requires 'path' (nothing to check the freshness of otherwise)")
        return errors


@dataclass
class CommandCriterion:
    """Checks that a named project command succeeds."""

    type: Literal["command"]  # discriminator for the criteria union
    run: str  # command name, must exist in ccpr.config.yml's `commands` mapping


@dataclass
class ReviewCriterion:
    """Checks that a named agent reviewed and confirmed something."""

    type: Literal["review"]  # discriminator for the criteria union
    by: str  # agent name that must perform the review
    check: str  # what the reviewer must confirm
    fresh: bool = False  # if true, an earlier review does not satisfy this criterion


@dataclass
class ManualCriterion:
    """Checks that a human manually confirmed something."""

    type: Literal["manual"]  # discriminator for the criteria union
    check: str  # what the human must confirm


@dataclass
class WorkItemsCriterion:
    """Checks the state of the run's work items via the configured
    work-item provider (see `ccpr.engine.workitems`) -- deterministic
    and machine-checkable, like `artifact`/`command`, never `pending`.

    `check` is a fixed enum, not a free-form command/path, because each
    one needs run-specific context (the run's `work_item`/`milestone`)
    that only `ccpr.engine.gate` has at evaluation time:

    - `epic-done`: no open item remains in the run's epic (the run's
      `work_item`, which must itself be of type `epic`).
    - `milestone-done`: no open item remains with the run's milestone.
    - `milestone-released`: the run's milestone is marked released (see
      `ccpr milestone release`).
    - `milestone-exists`: at least one milestone exists.
    - `epic-planned`: every item in the run's epic has a milestone.
    - `epic-bound`: the run has a work item bound (at `runs start` or later
      via `runs bind`) and it is of type `epic`.
    - `sprint-planned`: the run has a sprint recorded for its current
      iteration (`ccpr sprint start`) and at least one item (in any state) of the run's
      epic carries it.
    - `sprint-done`: every item of the run's epic that carries the current
      iteration's sprint is `done` or `wont-do`; the detail lists each of them
      with its state. An item moved to another sprint no longer counts.

    A run with no matching work item/milestone, or one that doesn't
    have the expected type, fails this criterion with a clear detail
    (a recipe/run configuration problem) rather than crashing; a
    tracker that is unreachable or misconfigured raises loudly instead
    -- see `ccpr.engine.gate.WorkItemsUnavailableError`.
    """

    type: Literal["workitems"]  # discriminator for the criteria union
    check: Literal[
        "epic-done",
        "milestone-done",
        "milestone-released",
        "milestone-exists",
        "epic-planned",
        "epic-bound",
        "sprint-planned",
        "sprint-done",
    ]


@dataclass
class InboxCriterion:
    """Checks that no inbox entry is `open` (every finding was converted or
    rejected with `ccpr inbox resolve`) and no finding waits in `incoming/`
    (not yet ingested). Needs no work-item provider; the detail lists the open
    entry ids and the number waiting.
    """

    type: Literal["inbox"]  # discriminator for the criteria union


@dataclass
class SprintBranchCriterion:
    """Checks that the sprint gate covers the whole sprint: the checkout is on the
    run's sprint branch (`sprint/<sprint name>`, see `ccpr.engine.gitops.sprint_branch`)
    and the branch the sprint started from (`sprint_base` in the run state) is
    merged into it, i.e. an ancestor of `HEAD`. Fails, never passes, for a run with no
    sprint or no recorded base branch. Needs no work-item provider.
    """

    type: Literal["sprint-branch"]  # discriminator for the criteria union


@dataclass
class UnchangedCriterion:
    """Checks that the given paths are unchanged since the phase started: no
    file under them differs from the phase's base commit, and no new file
    appeared under them (see `ccpr.engine.gate`).

    Each path is a git pathspec relative to the project root (a directory, a
    file or a glob such as `docs/**`); `.` is the whole project.
    """

    type: Literal["unchanged"]  # discriminator for the criteria union
    paths: list[str]  # pathspecs, relative to the project root, that must not change

    def validate(self):
        if not self.paths:
            return ["paths: at least one path is required"]
        return pathspec_problems("paths", self.paths)


@dataclass
class LandedCriterion:
    """Checks that a run in a worktree is ready to merge into the integration branch: the integration branch
    has no change outside `.ccpr-state/` that the run branch lacks, no merge is in progress in the worktree
    and the branch diff holds no protected path (see `ccpr.engine.landing`; `ccpr runs land` brings it about).
    A commit on the integration branch that only changes another run's outputs (review report, triage note,
    retro, test environment record, agent memory) does not count as a change the run branch lacks. In a
    definition of done the criterion is checked before the suite and again after it, and the second result
    is the one recorded.
    Fails, never passes, for a run without a worktree. Needs no work-item provider.
    """

    type: Literal["landed"]  # discriminator for the criteria union


def pathspec_problems(field_name, paths):
    """Error strings for every entry of `paths` that is not a plain pathspec
    inside the project (empty, absolute, containing `..`, or starting with the
    pathspec magic prefix `:`).
    """
    return [
        f"{field_name}[{i}]: {path!r} must be a non-empty path inside the project "
        "(no absolute path, no '..', no pathspec magic)"
        for i, path in enumerate(paths)
        if not path or path.startswith(("/", ":")) or ".." in path.split("/")
    ]


Criterion = (
    ArtifactCriterion
    | CommandCriterion
    | ReviewCriterion
    | ManualCriterion
    | WorkItemsCriterion
    | InboxCriterion
    | SprintBranchCriterion
    | UnchangedCriterion
    | LandedCriterion
)


def workitems_check_requires_epic_work_item(check):
    """True if this `WorkItemsCriterion` check needs the run's `work_item`
    to be of type `epic` (`epic-done`/`epic-planned`/`epic-bound`/
    `sprint-planned`/`sprint-done`). Shared by
    `Recipe.validate()`, `ccpr.resolver._cross_check()` and
    `ccpr.engine.runs.start()` so they can't drift on which checks carry
    this requirement.
    """
    return check in ("epic-done", "epic-planned", "epic-bound", "sprint-planned", "sprint-done")


def workitems_check_requires_milestone(check):
    """True if this `WorkItemsCriterion` check needs the run's own
    `milestone` (`milestone-done`, `milestone-released`); `milestone-exists`
    needs neither.
    """
    return check in ("milestone-done", "milestone-released")
