"""Step-prompt rules of the discovery phase the engine cannot check: it looks
for existing discovery or concept documents, the interview builds on them, and
an old verdict in one of them never becomes the outcome.
"""

from ccpr.paths import data_root
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _step(name):
    return " ".join((data_root() / "phases/p0-discovery" / f"{name}.md").read_text(encoding="utf-8").split())


def test_inventory_lists_existing_discovery_documents_under_starting_point():
    inventory = _step("inventory")

    for name_hint in ("discovery", "concept", "vision", "requirements", "PRD", "README"):
        assert name_hint in inventory
    assert "under `docs/` and the repo root" in inventory
    assert "or similar" in inventory
    assert "path and one line" in inventory
    assert "`docs/project/discovery.md` itself" in inventory


def test_interview_confirms_the_found_documents_and_asks_only_for_gaps():
    interview = _step("interview")

    assert "documents `inventory` found" in interview
    assert "confirm" in interview
    assert "only for what they leave open" in interview


def test_decide_shows_an_old_verdict_from_a_found_document_but_never_adopts_it():
    decide = _step("decide")

    assert "verdict" in decide
    assert "show it to the human" in decide
    assert "never adopt it" in decide


def test_inventory_leaves_the_tool_directories_out_of_the_document_search():
    inventory = _step("inventory")

    for directory in (".ccpr/", ".ccpr-local/", ".ccpr-state/", ".claude/"):
        assert f"`{directory}`" in inventory
    assert "from an earlier run" in inventory
