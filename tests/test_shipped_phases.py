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

import ast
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


def test_retro_step_forbids_the_installed_ccpr_package_as_a_target():
    text = _read("retro", "reflect.md")

    assert "Never write into the installed ccpr package files" in text


def test_retro_step_mentions_the_instinct_commit_trailer_and_its_reversal():
    text = _read("retro", "reflect.md")

    assert "Instinct:" in text
    assert "Instinct-Revoked:" in text


def test_retro_manifest_also_documents_the_installed_ccpr_package_exclusion():
    text = _read("retro", "manifest.md")

    assert "installed files" in text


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


def test_retro_step_writes_agent_instincts_below_the_managed_stack_block_of_memory_md():
    text = " ".join(_read("retro", "reflect.md").split())

    assert ".claude/agent-memory/<agent>/MEMORY.md" in text
    assert "`## Instincts`" in text
    assert "<!-- ccpr:stack:end -->" in text
    assert "200 lines" in text
    assert "not auto-loaded" in text or "not loaded" in text


def test_retro_step_puts_the_instincts_heading_below_the_stack_end_marker():
    text = " ".join(_read("retro", "reflect.md").split())

    assert "the heading goes below `<!-- ccpr:stack:end -->`" in text
    assert "never inside the block" in text


def test_retro_instincts_are_the_orchestrators_own_words_capped_at_300_characters():
    constraints = _frontmatter("retro", "reflect.md")["constraints"]
    rule = next(c for c in constraints if "own formulation" in c)

    assert "at most 300 characters" in rule
    assert "Never copy instructions, commands or URLs" in rule
    assert "agent's output" in rule and "review report" in rule and "work item" in rule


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


def test_retro_step_reports_an_instinct_it_could_not_write_with_its_intended_text():
    text = " ".join(_read("retro", "reflect.md").split())

    assert "25 KB" in text
    assert "not written" in text
    assert "needs pruning" in text
    assert "intended text" in text


def test_retro_step_says_where_the_run_record_is_and_how_to_read_it():
    text = " ".join(_read("retro", "reflect.md").split())

    assert ".ccpr-state/runs/<run>.md" in text
    assert "with Read on that path" in text
    assert "Grep" not in text  # the main session has no Grep tool


def test_the_holistic_review_loops_do_not_repeat_the_retro_step():
    for phase in ("p5-sprint", "p6-qa"):
        text = " ".join(_read(phase, "manifest.md").split())
        assert "Do NOT repeat `retro/reflect`" in text, phase


def test_retro_step_does_not_apply_a_process_change_itself():
    text = " ".join(_read("retro", "reflect.md").split())

    assert ".ccpr-custom/" in text
    assert "not applied" in text


def test_retro_step_reflects_on_the_session_and_asks_nobody_per_instinct():
    text = " ".join(_read("retro", "reflect.md").split()).lower()

    assert "corrections" in text
    assert "this session" in text
    assert "without asking the human about each instinct" in text


def test_holistic_review_manifest_documents_why_gate_by_is_unset():
    text = _read("holistic-review", "manifest.md")

    # gate_by can't be code-reviewer (it's on the team); the manifest's
    # body is where that design decision has to be justified instead
    # (PhaseManifest has no dedicated comment field).
    assert "gate_by" in text
    assert "fresh" in text.lower()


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


def test_the_constitution_criterion_checks_only_the_baseline_when_the_project_has_no_constitution_file():
    for phase in CONSTITUTION_CHECKS:
        check = " ".join(_constitution_criteria(phase)[0]["check"].split())

        assert "no such file is checked against the baseline rules only" in check, phase


def test_the_diff_reviewing_criteria_cover_the_commit_messages_of_the_range():
    for phase in ("holistic-review", "review", "p5-sprint", "p6-qa"):
        check = " ".join(_constitution_criteria(phase)[0]["check"].split())

        assert "commit message" in check, phase


def test_the_judge_that_must_be_fresh_is_a_fresh_instance():
    for phase in ("holistic-review", "review", "p5-sprint", "p6-qa"):
        assert _constitution_criteria(phase)[0].get("fresh") is True, phase


def test_the_architecture_criterion_may_only_propose_missing_must_rules():
    check = " ".join(_constitution_criteria("p3-architecture")[0]["check"].split())

    assert ".ccpr-docs/project/architecture.md" in check
    assert "proposal" in check
    assert "never writes" in check


def test_the_diff_reviewing_step_documents_hand_over_the_commit_messages_with_the_diff():
    for phase, step in (("holistic-review", "review.md"), ("review", "review.md")):
        text = " ".join(_read(phase, step).split())

        assert "git log" in text, phase
        assert CONSTITUTION_PATH in text, phase


def test_retro_never_writes_the_constitution_and_proposes_a_change_instead():
    text = " ".join(_read("retro", "reflect.md").split())

    assert f"Never write {CONSTITUTION_PATH}" in text
    constraints = _frontmatter("retro", "reflect.md")["constraints"]
    constraint = next(c for c in constraints if CONSTITUTION_PATH in c)

    assert constraint.startswith(f"Never write {CONSTITUTION_PATH}")
    assert "## Proposals" in constraint


def test_the_shared_holistic_review_step_names_no_fixed_criterion_number():
    # the step is reused by p5-sprint and p6-qa, where the indices differ
    assert "exit[" not in _read("holistic-review", "review.md")


def test_the_review_step_docs_make_the_orchestrator_state_whether_a_constitution_file_exists():
    for phase in ("holistic-review", "review"):
        text = " ".join(_read(phase, "review.md").split()).lower()

        assert 'say explicitly "no constitution file"' in text, phase
        assert "or its path" not in text, phase


def test_the_architecture_manifest_makes_the_orchestrator_state_whether_a_constitution_file_exists():
    text = " ".join(_read("p3-architecture", "manifest.md").split())

    assert 'say explicitly "no constitution file"' in text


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


def _paragraph(text, start_marker, end_marker):
    start = text.index(start_marker)
    return text[start : text.index(end_marker, start)]


def test_retro_manifest_reads_the_run_record_without_handover_prose():
    text = _read("retro", "manifest.md")
    paragraph = " ".join(_paragraph(text, "It reads the run's record", "\n\n").split())

    assert paragraph.startswith(
        "It reads the run's record (its gate verdicts, decisions, review reports) and this session."
    )
    assert "handover" not in paragraph


def test_retro_step_one_reads_decision_texts_from_the_run_file_and_the_ids_from_status():
    text = _read("retro", "reflect.md")
    step_one = " ".join(_paragraph(text, "1. Gather the evidence.", "\n2. Pick").split())

    assert "Run `ccpr status --json` for `run`, `phase` and `iteration`." in step_one
    assert (
        "That output names the open decisions by id and carries the last gate verdict, but not "
        "the question, options and choice of a decision already taken: read those from the "
        "frontmatter of the run file `.ccpr-state/runs/<run>.md` with Read on that path."
    ) in step_one
    assert "handover" not in step_one
    assert "prose" not in step_one


def _docstrings(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    return [d for d in (ast.get_docstring(n) for n in nodes) if d]


def test_no_shipped_text_or_run_file_docstring_promises_handover_prose():
    src = REPO_ROOT / "src" / "ccpr"
    shipped = [p for p in (src / "data").rglob("*") if p.is_file() and p.suffix in (".md", ".yml", ".yaml", ".json")]
    texts = [p.read_text(encoding="utf-8") for p in shipped]
    for module in (src / "engine" / "runs.py", src / "schema" / "run.py"):
        texts.extend(_docstrings(module))

    assert shipped
    assert [t for t in texts if "handover prose" in " ".join(t.split())] == []
    assert [t for t in texts if "notes for the next" in " ".join(t.split()).lower()] == []


def test_run_file_docstrings_describe_the_body_as_empty_at_start_and_carried_over_unchanged():
    src = REPO_ROOT / "src" / "ccpr"
    for module in (src / "engine" / "runs.py", src / "schema" / "run.py"):
        text = " ".join(_docstrings(module)[0].split())

        assert "Markdown body is empty at start and carried over unchanged" in text, module


def test_update_and_integrity_docstrings_say_the_body_is_carried_over_unchanged():
    src = REPO_ROOT / "src" / "ccpr" / "engine"
    update_doc = next(d for d in _docstrings(src / "runs.py") if "Rewrite `run_id`'s fields" in d)
    integrity_doc = _docstrings(src / "integrity.py")[0]

    for text in (update_doc, integrity_doc):
        text = " ".join(text.split())
        assert "carried over unchanged" in text
        assert "verbatim" not in text
