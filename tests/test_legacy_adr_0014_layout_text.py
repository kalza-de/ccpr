"""ADR 0014 (project file layout), the dated pointers in the records it supersedes in part, and its README row."""

import ast
import json
from pathlib import Path

import pytest
from _cli_engine_test_helpers import make_project, run_ccpr

TESTS = Path(__file__).resolve().parent
ADR_DIR = TESTS.parent / "docs" / "adr"
POINTER = (
    "*19.11.2026: superseded in part by [ADR 0014](0014-project-file-layout.md): the project's own recipes and "
    "phases are in `.ccpr-custom/` now.*"
)


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def _adr():
    return _flat(ADR_DIR / "0014-project-file-layout.md")


def _test_names(file_name):
    tree = ast.parse((TESTS / file_name).read_text(encoding="utf-8"))
    return {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}


def test_the_record_is_accepted_on_19_11_2026_and_relates_to_the_records_it_changes():
    adr = _adr()
    assert adr.startswith(
        "# 0014 Project file layout - Status: Accepted 19.11.2026 - Date: 19.11.2026 - Related: IC-228,"
    )
    for number in ("0004-run-state-flow-and-gate-engine", "0006-installation-model", "0007-recipe-and-phase-model"):
        assert f"[ADR {number[:4]}]({number}.md)" in adr
    assert "[ADR 0009](0009-installation-as-a-python-package.md)" in adr


def test_the_three_places_and_their_owners_are_in_the_table():
    adr = _adr()
    assert "| `.ccpr-custom/` | the project's own recipes and phases | the project |" in adr
    assert (
        "| `.ccpr-docs/` | ccpr's output documents: `project/`, `reviews/`, `retros/`, `bugfix/`, `releases/`, "
        "`test-env/` | the agents; the engine commits them |"
    ) in adr
    assert "| `.ccpr-state/` | run state, inbox, work items of the `files` provider | the engine only |" in adr


def test_ccpr_docs_is_tracked_and_never_ignored_and_the_behaviours_it_names_are_tested():
    assert (
        "`.ccpr-docs/` is tracked and never ignored. The engine commits these documents at `ccpr step done` and at a "
        "gate pass, and `ccpr step done` refuses a declared output that git ignores; the gate and the next run read "
        "them from the repository. `ccpr init` writes no ignore rule for `.ccpr-docs/`, and a test pins it."
    ) in _adr()
    assert "test_step_done_refuses_an_output_that_is_gitignored" in _test_names("test_cli_engine_step_outputs.py")
    assert "test_a_document_under_ccpr_docs_is_committed_at_the_gate_pass" in _test_names("test_legacy_outputs.py")
    assert "test_init_leaves_ccpr_docs_unignored_and_writes_no_ignore_for_it" in _test_names("test_legacy_outputs.py")


def test_there_is_no_automatic_migration_and_a_refusal_moves_nothing(tmp_path):
    assert (
        "There is no automatic migration. A project that still has `.ccpr-local/` or ccpr's files under the old "
        "`docs/` directories gets a loud refusal that names the `git mv` (or `mv`) commands; nothing is moved for it."
    ) in _adr()
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    old = project_root / "docs" / "reviews" / f"{run_id}-review.md"
    old.parent.mkdir(parents=True)
    old.write_text("x\n", encoding="utf-8")

    refused = run_ccpr(project_root, "step", "done", "investigate")

    assert (
        refused.returncode == 1
        and "git mv" not in refused.stderr
        and "`mkdir -p .ccpr-docs/reviews && mv " in (refused.stderr)
    )
    assert old.is_file() and not (project_root / ".ccpr-docs").exists()


def test_only_ccprs_own_files_count_and_the_steps_are_in_the_storage_page():
    assert (
        "Only ccpr's own files count as old: the fixed project documents and the files named after a run of the "
        "project, so a project's own `docs/reviews/notes.md` stays."
    ) in _adr()
    assert "test_the_projects_own_files_under_docs_pass" in _test_names("test_legacy_outputs.py")
    assert 'The steps are in the "Upgrading to 0.6.0" section of the [storage page](../handbook/storage.md).' in _adr()


def test_the_two_human_decisions_are_recorded_and_the_init_one_is_tested():
    adr = _adr()
    assert "Decisions taken by the human on 19.11.2026:" in adr
    assert (
        "1. The grep test that keeps old paths out covers `src/`, `tests/`, `README.md`, `docs/handbook/` and "
        "`docs/concept.md`. Accepted ADRs get only a dated pointer to this record, and history reports stay as written."
    ) in adr
    assert (
        "2. `ccpr init` stops with the `git mv` message when `.ccpr-local/` exists and creates no `.ccpr-custom/recipes`."
    ) in adr
    assert "test_init_stops_on_a_legacy_dir_and_creates_no_custom_recipes" in _test_names("test_legacy_local_dir.py")
    assert "test_no_file_outside_the_allowlist_names_the_old_layout" in _test_names(
        "test_no_legacy_layout_references.py"
    )


def test_the_consequences_are_stated_and_the_load_ones_are_tested():
    adr = _adr()
    assert (
        "Run files name no `docs/` path and inbox entries keep their location text and fingerprint, so both load "
        "unchanged after the upgrade."
    ) in adr
    assert (
        "A run started before the upgrade gets the refusal at its next command; the human runs the named commands "
        "and the run goes on."
    ) in adr
    assert (
        "The human edits the lines of `.claude/rules/*.md` that name the old paths; ccpr does not touch those files."
    ) in adr
    assert "A project's own `docs/` files are left alone." in adr
    handbook_tests = _test_names("test_legacy_handbook_upgrade_0_6_0.py")
    assert "test_a_run_started_before_the_upgrade_needs_no_change_to_its_run_file_and_goes_on_after_the_move" in (
        handbook_tests
    )
    assert "test_ccpr_leaves_the_rules_files_alone_and_a_rule_naming_an_old_path_refuses_nothing" in handbook_tests
    assert "test_an_entry_located_in_the_old_docs_layout_ingests_and_loads_with_its_fingerprint" in _test_names(
        "test_engine_inbox.py"
    )


@pytest.mark.parametrize(
    "name",
    [
        "0004-run-state-flow-and-gate-engine.md",
        "0006-installation-model.md",
        "0007-recipe-and-phase-model.md",
        "0009-installation-as-a-python-package.md",
    ],
)
def test_the_records_that_name_the_old_directory_carry_the_dated_pointer(name):
    flat = _flat(ADR_DIR / name)
    assert POINTER in flat
    assert flat.count(POINTER) == (2 if name.startswith("0009") else 1)


def test_each_pointer_stands_right_after_the_place_that_names_the_old_directory():
    assert "are not pinned: editing one is not drift and applies at once. " + POINTER in _flat(
        ADR_DIR / "0004-run-state-flow-and-gate-engine.md"
    )
    assert "[storage](../handbook/storage.md). " + POINTER in _flat(ADR_DIR / "0006-installation-model.md")
    assert "Load order and agents: [storage](../handbook/storage.md). " + POINTER in _flat(
        ADR_DIR / "0007-recipe-and-phase-model.md"
    )
    adr_0009 = _flat(ADR_DIR / "0009-installation-as-a-python-package.md")
    assert "(runs, inbox, work items of the `files` provider) | " + POINTER in adr_0009
    assert "processes into `.ccpr-local/`. " + POINTER in adr_0009


def test_the_readme_lists_the_record():
    readme = _flat(ADR_DIR / "README.md")
    assert (
        "- [0014](0014-project-file-layout.md): accepted: `.ccpr-custom/` for the project's recipes and phases, "
        "`.ccpr-docs/` (tracked, never ignored) for ccpr's output documents, `.ccpr-state/` for state; no automatic "
        "migration, a loud refusal names the `git mv` (IC-228)"
    ) in readme


def test_the_context_names_what_was_wrong_with_the_old_places():
    assert (
        "ccpr wrote its output documents (project documents, review reports, retros, triage notes, release records) "
        "into `docs/`, the directory a project uses for its own documentation, and kept the project's own recipes "
        "and phases in `.ccpr-local/`. A project's own `docs/reviews/` could not be told from ccpr's, and the two "
        "project-owned places had unlike names."
    ) in _adr()
    assert "Three places, one per owner and purpose:" in _adr()
