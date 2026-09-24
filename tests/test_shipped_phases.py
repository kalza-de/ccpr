"""Guard tests for the shipped `phases/*.md` library phases (IC-26):
`holistic-review` and `postmortem`.

Content tests, not schema tests: `ccpr check` (see test_cli.py) and
`tests/test_resolver.py`'s
`test_resolver_resolves_a_fixture_playbook_using_both_library_phases`
already validate these against their schemas and cross-file
references. This file checks the *content* ccpr ships as reusable
building blocks -- guards that a schema/resolver pass can't express,
such as "the postmortem step never proposes writing into the shipped
submodule itself."
"""

from pathlib import Path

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


def test_postmortem_step_forbids_the_ccpr_submodule_as_a_proposal_target():
    text = _read("postmortem", "reflect.md")

    assert ".ccpr/" in text
    assert "never" in text.lower()


def test_postmortem_step_mentions_the_instinct_commit_trailer():
    text = _read("postmortem", "reflect.md")

    assert "Instinct:" in text


def test_postmortem_manifest_also_documents_the_ccpr_submodule_exclusion():
    text = _read("postmortem", "manifest.md")

    assert ".ccpr/" in text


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
