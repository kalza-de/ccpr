"""Guard tests for the shipped `phases/*.md` library phases (IC-26):
`holistic-review` and `retro`.

Content tests, not schema tests: `ccpr check` (see test_cli.py) and
`tests/test_resolver.py`'s
`test_resolver_resolves_a_fixture_recipe_using_both_library_phases`
already validate these against their schemas and cross-file
references. This file checks the *content* ccpr ships as reusable
building blocks -- guards that a schema/resolver pass can't express,
such as "the retro step never proposes writing into the installed
ccpr package itself."
"""

from pathlib import Path

import yaml
from ccpr.paths import data_root
from ccpr.schema.frontmatter import extract_frontmatter

REPO_ROOT = Path(__file__).resolve().parent.parent
PHASES_DIR = data_root() / "phases"

FORBIDDEN_SUBSTRINGS = (
    "~/.claude",
    # Unlike agents/*.md, neither "handover" nor "instinct" is banned
    # here: the word is ordinary vocabulary (a run is handed over
    # between sessions), and "Instinct:"/
    # "Instinct-Revoked:" is this phase's own commit-trailer convention
    # (see test_retro_step_mentions_the_instinct_commit_trailer_and_its_reversal
    # below) -- a learning incorporated as a change, not the old
    # confidence-scored instinct *store* agents/*.md's ban strips from
    # agent bodies. Both are current, official ccpr vocabulary here.
)


def _read(*parts):
    return PHASES_DIR.joinpath(*parts).read_text(encoding="utf-8")


def _phase_files():
    return sorted(PHASES_DIR.glob("*/*.md"))


def test_holistic_review_and_retro_directories_exist_with_a_manifest_and_a_step():
    for phase_id, step_id in (("holistic-review", "review"), ("retro", "reflect")):
        assert (PHASES_DIR / phase_id / "manifest.md").is_file()
        assert (PHASES_DIR / phase_id / f"{step_id}.md").is_file()


def _frontmatter(*parts):
    return yaml.safe_load(extract_frontmatter(_read(*parts)).text)


def test_retro_is_done_by_the_orchestrator_and_needs_no_team():
    assert _frontmatter("retro", "reflect.md")["agent"] == "orchestrator"
    assert _frontmatter("retro", "manifest.md")["team"] == []


def test_retro_exit_is_a_machine_checked_report_and_nothing_manual():
    exit_criteria = _frontmatter("retro", "manifest.md")["exit"]

    assert [c["type"] for c in exit_criteria] == ["artifact"]
    assert exit_criteria[0]["path"] == ".ccpr-docs/retros/{run}-{phase}-{iteration}.md"
    assert exit_criteria[0]["sections"] == [
        "What happened",
        "Went well",
        "Went wrong",
        "Instincts",
        "Proposals",
    ]


def test_retro_report_is_per_phase_and_iteration_in_every_trigger():
    for parts in (
        ("retro", "manifest.md"),
        ("p4-planning", "manifest.md"),
        ("p5-sprint", "manifest.md"),
        ("p6-qa", "manifest.md"),
    ):
        criteria = _frontmatter(*parts)["exit"]
        paths = [c["path"] for c in criteria if c.get("path", "").startswith(".ccpr-docs/retros/")]
        assert paths == [".ccpr-docs/retros/{run}-{phase}-{iteration}.md"], parts


def test_no_shipped_phase_file_leaks_old_system_or_personal_references():
    offenders = []
    for path in _phase_files():
        lower = path.read_text(encoding="utf-8").lower()
        for needle in FORBIDDEN_SUBSTRINGS:
            if needle in lower:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: contains {needle!r}")

    assert not offenders, "Old-system references found:\n" + "\n".join(offenders)


# --- the project constitution (IC-117) ---------------------------------------

CONSTITUTION_PATH = ".claude/rules/constitution.md"
CONSTITUTION_CHECKS = {
    # phase -> the agent that judges the criterion
    "holistic-review": "code-reviewer",
    "review": "code-reviewer",
    "p5-sprint": "code-reviewer",
    "p6-qa": "code-reviewer",
    "p3-architecture": "senior-developer",
}


def _constitution_criteria(phase):
    exit_ = _frontmatter(phase, "manifest.md")["exit"]
    return [c for c in exit_ if c["type"] == "review" and "Must rule" in c["check"]]


def test_each_review_phase_has_a_review_criterion_that_no_must_rule_is_broken():
    for phase, judge in CONSTITUTION_CHECKS.items():
        criteria = _constitution_criteria(phase)

        assert len(criteria) == 1, phase
        assert criteria[0]["by"] == judge, phase
        assert CONSTITUTION_PATH in criteria[0]["check"], phase


def test_the_constitution_criterion_is_appended_so_the_earlier_criterion_ids_stay_put():
    for phase in CONSTITUTION_CHECKS:
        exit_ = _frontmatter(phase, "manifest.md")["exit"]
        # p5-sprint ends with the engine-checked sprint-branch criterion, appended after it
        appended_after = 1 if phase == "p5-sprint" else 0
        last_judged = exit_[len(exit_) - 1 - appended_after]

        assert "Must rule" in last_judged.get("check", ""), phase
        assert [c["type"] for c in exit_[len(exit_) - appended_after :]] == (
            ["sprint-branch"] if appended_after else []
        )


def test_the_judge_that_must_be_fresh_is_a_fresh_instance():
    for phase in ("holistic-review", "review", "p5-sprint", "p6-qa"):
        assert _constitution_criteria(phase)[0].get("fresh") is True, phase


def test_the_p5_sprint_team_has_every_role_the_build_step_starts():
    # The team guard lets a subagent start only if it is on the team or judges an exit
    # criterion; build.md starts these three per item, so they must all be on the team.
    build = _read("p5-sprint", "build.md")
    team = _frontmatter("p5-sprint", "manifest.md")["team"]

    for role in ("senior-developer", "code-reviewer", "qa-tester"):
        assert f"`{role}`" in build, role
        assert role in team, role
    qa = [c for c in _frontmatter("p5-sprint", "manifest.md")["exit"] if c.get("by") == "qa-tester"]
    assert qa and all(c.get("fresh") is True for c in qa), "a judge on the team must be a fresh instance"
