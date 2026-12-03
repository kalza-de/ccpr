"""Recipe resolver: loads every recipe/phase/agent across all
configured sources and runs the cross-file checks the per-file schema
pipeline (`ccpr.schema.check`) can't: unknown `use`/`handoff`/agent
references, duplicate ids across sources, missing or orphan step files,
`based_on` staleness.

Source order is fixed: ccpr's own data root, each `recipe_sources` entry
(config order), then the project's `.ccpr-custom/`. Sources may only
*add* recipe/phase ids, never redefine one, so a duplicate id is an
error, not a merge.

Agents come from two places: ccpr's own `agents/` (in the data root) and the
project's `.ccpr-custom/agents/` (own agents, see `load_project_agents`). A
`recipe_sources` directory cannot add agents; an `agents/` directory in it is ignored.

`resolve()` takes an already-parsed `ProjectConfig` (or `None`); `load_config()`
is the one lookup that produces it; the config only adds `recipe_sources`.
`command` criteria are not cross-checked against `commands`: that table is
empty until the planning phase writes it, so the gate reports a missing
command when the criterion runs.
"""

import dataclasses
import os
from dataclasses import dataclass, field
from pathlib import Path

from .schema import document
from .schema.check import CONFIG_FILENAME
from .schema.config import ProjectConfig
from .legacy_layout import LEGACY_LOCAL_DIR, legacy_local_dir_message
from .schema.criteria import (
    ReviewCriterion,
    WorkItemsCriterion,
    workitems_check_requires_epic_work_item,
    workitems_check_requires_milestone,
)
from .schema.document import Issue
from .schema.phase import ParallelStep, PhaseManifest, split_step_reference
from .schema.agent import CLAUDE_CODE_BUILTIN_AGENTS
from .schema.recipe import BASED_ON_PATTERN, ID_PATTERN, Recipe
from .schema.step import ORCHESTRATOR_AGENT, Step

LOCAL_SOURCE_DIR = ".ccpr-custom"
_FORBIDDEN_PROJECT_AGENT_FIELDS = ("permissionMode", "hooks")
_OLD_RECIPES_DIR = "playbooks"  # pre-rename directory name, refused with a pointer


@dataclass(frozen=True)
class ConfigLoad:
    """What `load_config()` found: `path` is None when there is no config;
    `config` is None when there is none or it is invalid; `issues` holds the
    validation issues of a present-but-invalid file.
    """

    path: Path | None
    config: ProjectConfig | None
    issues: tuple[Issue, ...] = ()

    @property
    def error(self):
        """One line naming the file and its validation issues, or None if the
        config is absent or valid.
        """
        if not self.issues:
            return None
        return f"{self.path} is invalid: " + "; ".join(issue.format() for issue in self.issues)


def load_config(project_root):
    """Locate and load the project root's `ccpr.config.yml`. No project root or no
    file there means no config: ccpr's own root is never consulted, because a
    host project would then silently inherit ccpr's own config. A present file is
    the config even if invalid.
    """
    if project_root is None:
        return ConfigLoad(None, None)
    # `os.path.lexists`, not `is_file()`: a directory, FIFO or dangling symlink under
    # the config's name is a broken config, not an absent one.
    path = Path(project_root) / CONFIG_FILENAME
    if not os.path.lexists(path):
        return ConfigLoad(None, None)
    if not path.is_file():
        return ConfigLoad(path, None, (Issue(str(path), "<config>", "is not a regular file"),))

    result = document.load_yaml_document(path, ProjectConfig)
    if result.ok:
        return ConfigLoad(path, result.document)
    return ConfigLoad(path, None, tuple(result.issues))


@dataclass
class Source:
    """One location recipes/phases are loaded from."""

    name: str  # "ccpr", the configured recipe_sources entry, or ".ccpr-custom"
    kind: str  # "ccpr" | "shared" | "local"
    root: Path


@dataclass
class ResolvedPhaseEntry:
    """One phase within a resolved recipe, in that recipe's context."""

    use: str  # phase id
    manifest: PhaseManifest  # the phase's manifest, as loaded
    steps: list[Step]  # resolved step files, in manifest order (parallel groups flattened)
    step_groups: list[list[str]]  # step ids, grouped by parallel-group boundary (single-item = sequential)
    team: list[str]  # effective team: the recipe entry's override, else manifest.team
    gate_by: str | None  # manifest.gate_by, carried along for convenience
    outcomes: dict[str, str] | None  # this entry's outcome -> target mapping, if any
    repeat: str | None  # this entry's repeat mode, if any
    # step id -> the step document's file, wherever its source put it; lets the
    # engine point a subagent at the document it must follow.
    step_paths: dict[str, Path] = field(default_factory=dict)


@dataclass
class ResolvedRecipe:
    """A recipe with every phase entry resolved to its manifest and steps."""

    recipe: Recipe  # the recipe, as loaded
    source: Source  # where it was loaded from
    path: Path
    phases: list[ResolvedPhaseEntry]

    def entry(self, phase_id):
        """The phase entry for `phase_id`, or None if the recipe has no such phase."""
        return next((entry for entry in self.phases if entry.use == phase_id), None)


@dataclass
class Resolution:
    """The result of resolving every source: valid recipes plus issues."""

    sources: list[Source]
    recipes: dict[str, ResolvedRecipe]
    errors: list[Issue]
    warnings: list[Issue]

    def recipe(self, recipe_id):
        return self.recipes.get(recipe_id)


@dataclass
class _RecipeRecord:
    recipe: Recipe
    path: Path
    source: Source


@dataclass
class _PhaseRecord:
    manifest: PhaseManifest
    path: Path
    source: Source
    steps: dict  # step id -> (Step, Path)


def resolve(data_root, project_root=None, config=None):
    """Load and cross-check every recipe/phase across all sources.

    `data_root` is the directory holding ccpr's own `agents/`, `recipes/` and
    `phases/` (`ccpr.paths.data_root()`). `config` is an already-parsed
    `ProjectConfig` or `None`. `recipe_sources` and `.ccpr-custom/` are read
    from `project_root` only; without one only the packaged data is a source.
    Returns a `Resolution`.
    """
    data_root = Path(data_root)
    project_root = Path(project_root) if project_root is not None else None

    errors = []
    warnings = []

    sources, source_errors = _discover_sources(data_root, project_root, config)
    errors.extend(source_errors)

    shipped_agents, agent_errors = _load_agents(data_root)
    errors.extend(agent_errors)
    project_agents, project_agent_issues = load_project_agents(data_root, project_root)
    errors.extend(project_agent_issues)
    agents = {**project_agents, **shipped_agents}

    recipe_records = []
    phase_records = []
    for source in sources:
        records, issues = _load_recipes(source)
        recipe_records.extend(records)
        errors.extend(issues)

        records, issues = _load_phases(source)
        phase_records.extend(records)
        errors.extend(issues)

    recipes_by_id, dup_errors = _dedupe(recipe_records, lambda r: r.recipe.id, "recipe")
    errors.extend(dup_errors)

    phases_by_id, dup_errors = _dedupe(phase_records, lambda r: r.manifest.id, "phase")
    errors.extend(dup_errors)

    errors.extend(_check_step_completeness(phases_by_id))

    cross_errors, cross_warnings = _cross_check(recipes_by_id, phases_by_id, agents=agents, judge_agents=shipped_agents)
    errors.extend(cross_errors)
    warnings.extend(cross_warnings)

    errors.sort(key=lambda i: (i.file, i.field, i.reason))
    warnings.sort(key=lambda i: (i.file, i.field, i.reason))

    return Resolution(
        sources=sources,
        recipes=_build_resolved(recipes_by_id, phases_by_id),
        errors=errors,
        warnings=warnings,
    )


def _discover_sources(data_root, project_root, config):
    sources = [Source("ccpr", "ccpr", data_root)]
    errors = []
    if project_root is None:
        return sources, errors

    if config is not None and config.recipe_sources:
        for rel in config.recipe_sources:
            path = project_root / rel
            if not path.is_dir():
                errors.append(Issue("<config>", "recipe_sources", f"path {rel!r} does not exist: {path}"))
                continue
            sources.append(Source(rel, "shared", path))

    local_dir = project_root / LOCAL_SOURCE_DIR
    if local_dir.is_dir():
        sources.append(Source(LOCAL_SOURCE_DIR, "local", local_dir))

    legacy_message = legacy_local_dir_message(project_root)
    if legacy_message is not None:
        errors.append(Issue(str(project_root / LEGACY_LOCAL_DIR), LEGACY_LOCAL_DIR, legacy_message))

    old_local_dir = local_dir / _OLD_RECIPES_DIR
    if old_local_dir.is_dir():
        errors.append(
            Issue(
                str(old_local_dir),
                f"{LOCAL_SOURCE_DIR}/{_OLD_RECIPES_DIR}",
                f"old layout: '{_OLD_RECIPES_DIR}/' was renamed to 'recipes/' -- move the files there",
            )
        )

    return sources, errors


def _load_agents(data_root):
    agents_dir = Path(data_root) / "agents"
    agents = {}
    issues = []
    if not agents_dir.is_dir():
        return agents, issues

    for path in sorted(agents_dir.glob("*.md")):
        result = document.load_agent_document(path)
        issues.extend(result.issues)
        if not result.ok:
            continue
        if result.document.name == ORCHESTRATOR_AGENT:
            # Reserved step-`agent` sentinel (see schema.step): a real agent
            # by that name would make `agent: orchestrator` ambiguous, so
            # it is rejected rather than shadowed.
            issues.append(
                Issue(str(path), "name", f"{ORCHESTRATOR_AGENT!r} is reserved and must not name a real agent")
            )
            continue
        agents[result.document.name] = result.document
    return agents, issues


def load_project_agents(data_root, project_root):
    """`(agents, issues)` for the project's own agents in
    `<project_root>/.ccpr-custom/agents/<name>.md`: valid ones by name, and one
    issue per refused file or field. No project root has no own agents.
    """
    agents = {}
    issues = []
    if project_root is None:
        return agents, issues
    agents_dir = Path(project_root) / LOCAL_SOURCE_DIR / "agents"
    if not agents_dir.is_dir():
        return agents, issues

    shipped_names = {path.stem for path in (Path(data_root) / "agents").glob("*.md")}
    for path in sorted(agents_dir.glob("*.md")):
        result = document.load_agent_document(path, no_follow_symlink=True)
        issues.extend(result.issues)
        if not result.ok:
            continue
        name_issue = _project_agent_name_issue(path, shipped_names)
        field_issues = _project_agent_field_issues(path, result.document)
        issues.extend(([name_issue] if name_issue is not None else []) + field_issues)
        if name_issue is None and not field_issues:
            agents[result.document.name] = result.document
    return agents, issues


def agent_source_files(data_root, project_root):
    """`(files, issues)`: every agent definition `ccpr init` copies into
    `.claude/agents/`, the shipped ones and the project's valid own ones, sorted
    by file name; `issues` are those of the refused own agent files. The one
    source list of `sync_agents` and the self-test.
    """
    agents_dir = Path(data_root) / "agents"
    shipped = list(agents_dir.glob("*.md")) if agents_dir.is_dir() else []
    agents, issues = load_project_agents(data_root, project_root)
    own = [Path(project_root) / LOCAL_SOURCE_DIR / "agents" / f"{name}.md" for name in agents]
    return sorted(shipped + own, key=lambda path: path.name), issues


def _project_agent_field_issues(path, agent):
    """One issue per frontmatter field an own agent must not set: a null value counts as absent."""
    return [
        Issue(str(path), field, f"{field} is not allowed in an own agent")
        for field in _FORBIDDEN_PROJECT_AGENT_FIELDS
        if getattr(agent, field) is not None
    ]


def _project_agent_name_issue(path, shipped_names):
    name = path.stem
    if not ID_PATTERN.match(name):
        reason = f"agent name {name!r} must be lowercase letters, digits and single hyphens (like a recipe id)"
    elif name in shipped_names:
        reason = f"{name!r} is the name of a shipped agent"
    elif name == ORCHESTRATOR_AGENT:
        reason = f"{ORCHESTRATOR_AGENT!r} is reserved and must not name a real agent"
    elif name in CLAUDE_CODE_BUILTIN_AGENTS:
        reason = f"{name!r} is the name of a Claude Code built-in agent"
    else:
        return None
    return Issue(str(path), "name", reason)


def shipped_agent_names(data_root):
    """Sorted names of the agents shipped under `<data_root>/agents/`."""
    agents, _ = _load_agents(data_root)
    return sorted(agents)


def _load_recipes(source):
    dir_ = source.root / "recipes"
    records = []
    issues = []
    if not dir_.is_dir():
        return records, issues

    for path in sorted(dir_.glob("*.md")):
        result = document.load_markdown_document(path, Recipe)
        issues.extend(result.issues)
        if result.ok:
            records.append(_RecipeRecord(result.document, path, source))
    return records, issues


def _load_phases(source):
    dir_ = source.root / "phases"
    records = []
    issues = []
    if not dir_.is_dir():
        return records, issues

    for phase_dir in sorted(p for p in dir_.iterdir() if p.is_dir()):
        manifest_path = phase_dir / "manifest.md"
        if not manifest_path.is_file():
            issues.append(Issue(str(phase_dir), "<phase>", "missing manifest.md"))
            continue

        manifest_result = document.load_markdown_document(manifest_path, PhaseManifest)
        issues.extend(manifest_result.issues)

        steps = {}
        for step_path in sorted(phase_dir.glob("*.md")):
            if step_path.name == "manifest.md":
                continue
            step_result = document.load_step_document(step_path)
            issues.extend(step_result.issues)
            if not step_result.ok:
                continue

            step_id = step_result.document.id
            if step_id in steps:
                first_path = steps[step_id][1]
                issues.append(
                    Issue(
                        str(step_path),
                        "id",
                        f"duplicate step id {step_id!r} in {phase_dir}, also defined at {first_path}",
                    )
                )
                continue
            steps[step_id] = (step_result.document, step_path)

        if manifest_result.ok:
            records.append(_PhaseRecord(manifest_result.document, manifest_path, source, steps))
    return records, issues


def _dedupe(records, key, kind_label):
    by_id = {}
    errors = []
    for record in records:
        record_id = key(record)
        if record_id in by_id:
            first = by_id[record_id]
            errors.append(
                Issue(
                    str(record.path),
                    "id",
                    f"duplicate {kind_label} id {record_id!r}, also defined at {first.path}",
                )
            )
            continue
        by_id[record_id] = record
    return by_id, errors


def _lookup_step_reference(reference, record, phases_by_id):
    """`((Step, Path), None)` for a `<phase-id>/<step-id>` entry of `record`'s
    manifest, else `(None, error message)`. Only the step file is taken from
    the other phase, never its manifest."""
    phase_id, step_id = split_step_reference(reference)
    if phase_id == record.manifest.id:
        return None, f"step reference {reference!r}: a phase must not reference its own steps in the qualified form"
    other = phases_by_id.get(phase_id)
    if other is None:
        return None, f"step reference {reference!r}: phase {phase_id!r} not found"
    if step_id in other.steps:
        return other.steps[step_id], None
    return (
        None,
        f"step reference {reference!r}: phase {phase_id!r} has no step file '{step_id}.md' (not found or invalid)",
    )


def _team_issues(record, phases_by_id, team, file, field, team_source):
    """Every step of the phase (local or referenced) must run as the
    `orchestrator` or as a member of the effective `team`; the team guard
    would otherwise refuse the subagent at run time."""
    issues = []
    for step_ref, (step, _path) in _resolve_phase_steps(record, phases_by_id).items():
        if step.agent != ORCHESTRATOR_AGENT and step.agent not in team:
            issues.append(
                Issue(
                    file,
                    field,
                    f"phase {record.manifest.id!r}, step {step_ref!r}: agent {step.agent!r} "
                    f"is not in the effective team ({team_source}): {list(team)}",
                )
            )
    return issues


def _resolve_phase_steps(record, phases_by_id):
    """The phase's steps by manifest entry: a plain id maps to its own step
    file, a `<phase-id>/<step-id>` entry to the other phase's step file with
    the qualified string as the step's id. Unresolvable entries are left out
    (already reported by `_check_step_completeness`)."""
    resolved = {}
    for entry_id in _flatten_step_ids(record.manifest.steps):
        if split_step_reference(entry_id) is not None:
            target, _error = _lookup_step_reference(entry_id, record, phases_by_id)
            if target is not None:
                resolved[entry_id] = (dataclasses.replace(target[0], id=entry_id), target[1])
        elif entry_id in record.steps:
            resolved[entry_id] = record.steps[entry_id]
    return resolved


def _flatten_step_ids(manifest_steps):
    ids = []
    for entry in manifest_steps:
        if isinstance(entry, ParallelStep):
            ids.extend(entry.parallel)
        else:
            ids.append(entry)
    return ids


def _step_groups(manifest_steps, present_ids):
    """Manifest step order as groups: a `{parallel: [...]}` entry stays
    one group, a plain step id becomes its own single-item group. Step
    ids with no resolved step file are dropped (already reported by
    `_check_step_completeness`), matching how `steps` is built below.
    """
    groups = []
    for entry in manifest_steps:
        ids = entry.parallel if isinstance(entry, ParallelStep) else [entry]
        present = [step_id for step_id in ids if step_id in present_ids]
        if present:
            groups.append(present)
    return groups


def _check_step_completeness(phases_by_id):
    errors = []
    for record in phases_by_id.values():
        manifest_ids = _flatten_step_ids(record.manifest.steps)
        present_ids = set(record.steps)

        for step_id in manifest_ids:
            if split_step_reference(step_id) is not None:
                _target, reference_error = _lookup_step_reference(step_id, record, phases_by_id)
                if reference_error is not None:
                    errors.append(Issue(str(record.path), "steps", reference_error))
            elif step_id not in present_ids:
                errors.append(
                    Issue(
                        str(record.path),
                        "steps",
                        f"step {step_id!r} has no step file in {record.path.parent}",
                    )
                )

        for step_id in sorted(present_ids - set(manifest_ids)):
            step_path = record.steps[step_id][1]
            errors.append(
                Issue(
                    str(step_path),
                    "<file>",
                    f"orphan step file, not referenced by {record.path}'s steps",
                )
            )
    return errors


def _cross_check(recipes_by_id, phases_by_id, *, agents, judge_agents):
    """`agents` are all agents a team or step may name; `judge_agents` the shipped
    ones, the only agents that may judge (`gate_by`, a review criterion's `by`)."""
    errors = []
    warnings = []

    def check_judge(name, file, field):
        if name not in agents:
            errors.append(Issue(file, field, f"unknown agent {name!r}"))
        elif name not in judge_agents:
            errors.append(Issue(file, field, f"project agent {name!r} cannot judge: judging stays with shipped agents"))

    def check_criterion(criterion, file, field_prefix):
        if isinstance(criterion, ReviewCriterion):
            check_judge(criterion.by, file, f"{field_prefix}.by")

    for record in phases_by_id.values():
        manifest = record.manifest
        file = str(record.path)

        if manifest.gate_by is not None:
            check_judge(manifest.gate_by, file, "gate_by")

        for i, member in enumerate(manifest.team):
            if member not in agents:
                errors.append(Issue(file, f"team[{i}]", f"unknown agent {member!r}"))

        for i, criterion in enumerate(manifest.exit):
            check_criterion(criterion, file, f"exit[{i}]")

        for step_id, (step, step_path) in record.steps.items():
            # ORCHESTRATOR_AGENT (see `ccpr.schema.step`) never resolves
            # against `agents/`.
            if step.agent != ORCHESTRATOR_AGENT and step.agent not in agents:
                errors.append(Issue(str(step_path), "agent", f"unknown agent {step.agent!r}"))

        # A referenced step runs inside this phase, so its agent is checked
        # here too, reported at this manifest (the step file may be fine for
        # its own phase).
        for reference, (step, _step_path) in _resolve_phase_steps(record, phases_by_id).items():
            if split_step_reference(reference) is None:
                continue
            if step.agent != ORCHESTRATOR_AGENT and step.agent not in agents:
                errors.append(Issue(file, "steps", f"step reference {reference!r}: unknown agent {step.agent!r}"))

    phases_used_by_a_recipe = set()
    for record in recipes_by_id.values():
        recipe = record.recipe
        file = str(record.path)

        if recipe.based_on is not None:
            match = BASED_ON_PATTERN.match(recipe.based_on)
            ref_id, ref_version = match.group(1), int(match.group(2))
            ref_record = recipes_by_id.get(ref_id)
            if ref_record is None:
                errors.append(Issue(file, "based_on", f"recipe {ref_id!r} not found"))
            elif ref_version < ref_record.recipe.version:
                # Only staleness is flagged; a version >= the current one
                # points at an inconsistency elsewhere, not at this copy.
                warnings.append(
                    Issue(
                        file,
                        "based_on",
                        f"based on {ref_id}@{ref_version}, but the current version is {ref_record.recipe.version}",
                    )
                )

        # No "judge not on the graded team" check for dod[] review criteria
        # (unlike exit[] below): a DoD spans phases, so there is no single
        # effective team.
        for i, criterion in enumerate(recipe.dod or []):
            check_criterion(criterion, file, f"dod[{i}]")

        seen_phase_uses = set()
        for i, entry in enumerate(recipe.phases):
            if entry.use in seen_phase_uses:
                # ccpr.engine.flow finds a phase entry by id alone, so a
                # repeated id would always resolve to the first occurrence.
                errors.append(
                    Issue(file, f"phases[{i}].use", f"phase id {entry.use!r} is already used earlier in phases")
                )
                continue
            seen_phase_uses.add(entry.use)

            phase_record = phases_by_id.get(entry.use)
            if phase_record is None:
                errors.append(Issue(file, f"phases[{i}].use", f"unknown phase id {entry.use!r}"))
                continue

            manifest = phase_record.manifest
            team = entry.team if entry.team is not None else manifest.team
            phases_used_by_a_recipe.add(entry.use)
            team_source = "recipe override" if entry.team is not None else "manifest"
            errors.extend(_team_issues(phase_record, phases_by_id, team, file, f"phases[{i}]", team_source))
            if manifest.gate_by is not None and manifest.gate_by in team:
                errors.append(
                    Issue(
                        file,
                        f"phases[{i}]",
                        f"gate_by {manifest.gate_by!r} must not be a member of team "
                        "(also true after this entry's team override)",
                    )
                )

            for j, criterion in enumerate(manifest.exit):
                if isinstance(criterion, ReviewCriterion) and not criterion.fresh and criterion.by in team:
                    errors.append(
                        Issue(
                            str(phase_record.path),
                            f"exit[{j}].by",
                            f"review judge {criterion.by!r} must not be a member of the effective team "
                            "unless fresh: true (also true after this entry's team override)",
                        )
                    )
                # A manifest can be reused by recipes with different
                # work_item/milestone policies, so unlike a recipe's own
                # `dod` (checked in `Recipe.validate()`) its `exit`
                # criteria are checked per recipe.
                if isinstance(criterion, WorkItemsCriterion):
                    if workitems_check_requires_epic_work_item(criterion.check):
                        if recipe.work_item.mode == "none":
                            errors.append(
                                Issue(
                                    str(phase_record.path),
                                    f"exit[{j}]",
                                    f"{criterion.check!r} requires a work item, but recipe {recipe.id!r}'s "
                                    "work_item.mode is 'none'",
                                )
                            )
                        elif recipe.work_item.types is not None and "epic" not in recipe.work_item.types:
                            errors.append(
                                Issue(
                                    str(phase_record.path),
                                    f"exit[{j}]",
                                    f"{criterion.check!r} requires the work item to be an epic, but recipe "
                                    f"{recipe.id!r}'s work_item.types ({recipe.work_item.types}) excludes "
                                    "'epic'",
                                )
                            )
                    elif workitems_check_requires_milestone(criterion.check) and recipe.milestone.mode == "none":
                        errors.append(
                            Issue(
                                str(phase_record.path),
                                f"exit[{j}]",
                                f"{criterion.check!r} requires a milestone, but recipe {recipe.id!r}'s "
                                "milestone.mode is 'none'",
                            )
                        )

            if entry.team is not None:
                for j, member in enumerate(entry.team):
                    if member not in agents:
                        errors.append(Issue(file, f"phases[{i}].team[{j}]", f"unknown agent {member!r}"))

            for name, target in (entry.outcomes or {}).items():
                if target.startswith("handoff:"):
                    target_id = target.split(":", 1)[1]
                    if target_id not in recipes_by_id:
                        errors.append(
                            Issue(
                                file,
                                f"phases[{i}].outcomes.{name}",
                                f"handoff target {target_id!r} not found",
                            )
                        )

    # A phase no recipe uses has no recipe override: its manifest team is the team.
    for phase_id, record in phases_by_id.items():
        if phase_id not in phases_used_by_a_recipe:
            errors.extend(
                _team_issues(record, phases_by_id, record.manifest.team, str(record.path), "steps", "manifest")
            )

    return errors, warnings


def _build_resolved(recipes_by_id, phases_by_id):
    resolved = {}
    for recipe_id, record in recipes_by_id.items():
        phases = []
        for entry in record.recipe.phases:
            phase_record = phases_by_id.get(entry.use)
            if phase_record is None:
                continue  # already reported by _cross_check

            phase_steps = _resolve_phase_steps(phase_record, phases_by_id)
            steps = [step for step, _path in phase_steps.values()]
            step_groups = _step_groups(phase_record.manifest.steps, phase_steps)
            team = entry.team if entry.team is not None else phase_record.manifest.team

            phases.append(
                ResolvedPhaseEntry(
                    use=entry.use,
                    manifest=phase_record.manifest,
                    steps=steps,
                    step_groups=step_groups,
                    team=team,
                    gate_by=phase_record.manifest.gate_by,
                    outcomes=entry.outcomes,
                    repeat=entry.repeat,
                    step_paths={sid: path for sid, (_step, path) in phase_steps.items()},
                )
            )

        resolved[recipe_id] = ResolvedRecipe(record.recipe, record.source, record.path, phases)
    return resolved


def resolve_project(data_root, project_root):
    """`(config_load, resolution)` for a project: `load_config()` then `resolve()`
    with the loaded config. An invalid config resolves as if absent; the caller
    decides whether `config_load.error` matters.
    """
    config_load = load_config(project_root)
    resolution = resolve(data_root, project_root=project_root, config=config_load.config)
    return config_load, resolution
