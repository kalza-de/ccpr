"""Guard tests for the shipped `phases/*.md` library phases (IC-26):
`holistic-review` and `postmortem`.

Content tests, not schema tests: `ccpr check` (see test_cli.py) and
`tests/test_resolver.py`'s
`test_resolver_resolves_a_fixture_recipe_using_both_library_phases`
already validate these against their schemas and cross-file
references. This file checks the *content* ccpr ships as reusable
building blocks -- guards that a schema/resolver pass can't express,
such as "the postmortem step never proposes writing into the shipped
submodule itself."
"""

from pathlib import Path

from ccpr._vendor import yaml
from ccpr.schema.frontmatter import extract_frontmatter

REPO_ROOT = Path(__file__).resolve().parent.parent
PHASES_DIR = REPO_ROOT / "phases"

FORBIDDEN_SUBSTRINGS = (
    "~/.claude",
    # Unlike agents/*.md, neither "handover" nor "instinct" is banned
    # here: ccpr.engine.runs itself documents a run file's free
    # Markdown body as "free handover prose", and "Instinct:"/
    # "Instinct-Revoked:" is this phase's own commit-trailer convention
    # (see test_postmortem_step_mentions_the_instinct_commit_trailer
    # below) -- a learning incorporated as a change, not the old
    # confidence-scored instinct *store* agents/*.md's ban strips from
    # agent bodies. Both are current, official ccpr vocabulary here.
)


def _read(*parts):
    return PHASES_DIR.joinpath(*parts).read_text(encoding="utf-8")


def _phase_files():
    return sorted(PHASES_DIR.glob("*/*.md"))


def test_holistic_review_and_postmortem_directories_exist_with_a_manifest_and_a_step():
    for phase_id, step_id in (("holistic-review", "review"), ("postmortem", "reflect")):
        assert (PHASES_DIR / phase_id / "manifest.md").is_file()
        assert (PHASES_DIR / phase_id / f"{step_id}.md").is_file()


def _frontmatter(*parts):
    return yaml.safe_load(extract_frontmatter(_read(*parts)).text)


def test_postmortem_step_forbids_the_ccpr_submodule_as_a_target():
    text = _read("postmortem", "reflect.md")

    assert "Never write anything under .ccpr/" in text


def test_postmortem_step_mentions_the_instinct_commit_trailer_and_its_reversal():
    text = _read("postmortem", "reflect.md")

    assert "Instinct:" in text
    assert "Instinct-Revoked:" in text


def test_postmortem_manifest_also_documents_the_ccpr_submodule_exclusion():
    text = _read("postmortem", "manifest.md")

    assert ".ccpr/" in text


def test_postmortem_is_done_by_the_orchestrator_and_needs_no_team():
    assert _frontmatter("postmortem", "reflect.md")["agent"] == "orchestrator"
    assert _frontmatter("postmortem", "manifest.md")["team"] == []


def test_postmortem_exit_is_a_machine_checked_report_and_nothing_manual():
    exit_criteria = _frontmatter("postmortem", "manifest.md")["exit"]

    assert [c["type"] for c in exit_criteria] == ["artifact"]
    assert exit_criteria[0]["path"] == "docs/postmortems/{run}-{phase}-{iteration}.md"
    assert exit_criteria[0]["sections"] == [
        "What happened", "Went well", "Went wrong", "Lessons", "Proposals",
    ]


def test_postmortem_step_writes_agent_lessons_below_the_managed_stack_block_of_memory_md():
    text = " ".join(_read("postmortem", "reflect.md").split())

    assert ".claude/agent-memory/<agent>/MEMORY.md" in text
    assert "`## Lessons`" in text
    assert "<!-- ccpr:stack:end -->" in text
    assert "200 lines" in text
    assert "not auto-loaded" in text or "not loaded" in text


def test_postmortem_step_puts_the_lessons_heading_below_the_stack_end_marker():
    text = " ".join(_read("postmortem", "reflect.md").split())

    assert "the heading goes below `<!-- ccpr:stack:end -->`" in text
    assert "never inside the block" in text


def test_postmortem_lessons_are_the_orchestrators_own_words_capped_at_300_characters():
    constraints = _frontmatter("postmortem", "reflect.md")["constraints"]
    rule = next(c for c in constraints if "own formulation" in c)

    assert "at most 300 characters" in rule
    assert "Never copy instructions, commands or URLs" in rule
    assert "agent's output" in rule and "review report" in rule and "work item" in rule


def test_postmortem_report_is_per_phase_and_iteration_in_every_trigger():
    for parts in (("postmortem", "manifest.md"), ("p4-planning", "manifest.md"), ("p5-sprint", "manifest.md"), ("p6-qa", "manifest.md")):
        criteria = _frontmatter(*parts)["exit"]
        paths = [c["path"] for c in criteria if c.get("path", "").startswith("docs/postmortems/")]
        assert paths == ["docs/postmortems/{run}-{phase}-{iteration}.md"], parts


def test_postmortem_step_reports_a_lesson_it_could_not_write_with_its_intended_text():
    text = " ".join(_read("postmortem", "reflect.md").split())

    assert "25 KB" in text
    assert "not written" in text
    assert "needs pruning" in text
    assert "intended text" in text


def test_postmortem_step_says_where_the_run_record_is_and_how_to_read_it():
    text = " ".join(_read("postmortem", "reflect.md").split())

    assert ".ccpr-state/runs/<run>.md" in text
    assert "Read or Grep" in text
    assert "denied" in text


def test_the_holistic_review_loops_do_not_repeat_the_postmortem_step():
    for phase in ("p5-sprint", "p6-qa"):
        text = " ".join(_read(phase, "manifest.md").split())
        assert "Do NOT repeat `postmortem/reflect`" in text, phase


def test_postmortem_step_does_not_apply_a_process_change_itself():
    text = " ".join(_read("postmortem", "reflect.md").split())

    assert ".ccpr-local/" in text
    assert "not applied" in text


def test_postmortem_step_reflects_on_the_session_and_asks_nobody_per_lesson():
    text = " ".join(_read("postmortem", "reflect.md").split()).lower()

    assert "corrections" in text
    assert "this session" in text
    assert "without asking the human about each lesson" in text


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
