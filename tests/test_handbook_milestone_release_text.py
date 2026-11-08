"""Pins the handbook text for `ccpr milestone release` and the `released` flag.

Each claim names the behaviour test that backs it:

- `[released]` marker and `released` key of `list`:
  test_commands_workitem_cmd.py::test_milestone_list_marks_a_released_milestone_and_json_has_the_key
- `files` stores `released: true`:
  test_engine_workitems.py::test_release_milestone_stores_released_true_and_returns_the_milestone
- `files` commit subject:
  test_cli_engine_state_commits.py::test_milestone_release_commits_milestones_yml
- `youtrack` engine mode sets the milestone value released:
  test_engine_workitems_youtrack.py::test_release_milestone_in_engine_mode_posts_released_true_to_the_fix_version
- human mode refuses, no request, exit 1:
  test_commands_workitem_cmd.py::test_milestone_release_with_youtrack_in_human_mode_exits_1_names_the_tracker_and_sends_no_request
- unknown / already released, exit 1, nothing written:
  test_commands_workitem_cmd.py::test_milestone_release_of_an_unknown_milestone_is_an_engine_error_and_writes_nothing
  test_commands_workitem_cmd.py::test_milestone_release_of_a_released_milestone_is_an_engine_error_and_writes_nothing
- `roadmap --json` key:
  test_commands_roadmap_cmd.py::test_roadmap_json_shows_whether_a_milestone_is_released
- the key is written only when true (unreleased milestone has no key; released one has `released: true`):
  test_engine_workitems.py::test_a_created_milestone_is_written_without_the_released_key
  test_engine_workitems.py::test_releasing_one_milestone_writes_released_true_only_for_that_one
  test_engine_workitems.py::test_an_unreleased_milestone_file_has_only_the_keys_an_older_ccpr_allows
- an older ccpr rejects the key as `unknown field` (not testable in-suite without an old install; the loader rule
  is pinned by the schema loader tests):
  test_schema_loader.py::test_unknown_field_is_reported_with_field_path
- missing key reads as not released:
  test_engine_workitems.py::test_a_milestones_file_without_the_released_key_loads_as_not_released
- the kill-recovery row names `milestone release` next to `milestone add` (same atomic write and commit):
  test_ending_a_run_handbook_lists_milestone_release_in_the_kill_recovery_row below
- the command is a writing one (not in the read-only list):
  test_commands_workitem_cmd.py::test_milestone_release_is_not_a_read_only_command
"""

from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"


def _flat(text):
    return " ".join(text.split())


def _milestone_section():
    text = (DOCS / "handbook" / "commands.md").read_text(encoding="utf-8")
    start = text.index("### `ccpr milestone`")
    end = text.index("### `ccpr roadmap`", start)
    return _flat(text[start:end])


def test_commands_handbook_describes_milestone_release_and_the_list_marker():
    section = _milestone_section()

    assert "ccpr milestone release [--json] <name>" in section
    assert (
        "`list` is read-only; it marks a released milestone with `[released]`, and its `--json` has a "
        "`released` key per milestone."
    ) in section


def test_commands_handbook_describes_what_release_stores_per_provider():
    section = _milestone_section()

    assert (
        "With `files` it stores `released: true` in `.ccpr-state/milestones.yml` and commits "
        "`chore(ccpr): milestone <name> release`."
    ) in section
    assert (
        "With `youtrack` and `milestone_mode: engine` it sets the milestone's value in `milestone_field` released in the tracker."
    ) in section


def test_commands_handbook_describes_the_refusals_of_release():
    section = _milestone_section()

    assert (
        "With `milestone_mode: human` it refuses, sends no request and exits `1`; mark that value "
        "released in the tracker instead."
    ) in section
    assert (
        "An unknown or an already released milestone is refused with exit `1` and nothing is written."
    ) in section


def test_commands_handbook_says_roadmap_json_carries_the_released_key():
    assert "The `released` key of `ccpr roadmap --json` follows the same flag." in _milestone_section()


def test_commands_handbook_classifies_milestone_release_with_milestone_add():
    text = (DOCS / "handbook" / "commands.md").read_text(encoding="utf-8")

    assert (
        "| `item add`, `item set`, `milestone add`, `milestone release` | main session or a human terminal | request |"
    ) in text


def test_storage_handbook_describes_the_released_flag():
    text = (DOCS / "handbook" / "storage.md").read_text(encoding="utf-8")

    assert (
        "| All milestones. The `released: true` key is written only for a released milestone; a missing key "
        "means not released. Once a milestone is released, a ccpr older than `milestone release` cannot read "
        "the file (`unknown field`). `files` provider only. "
        "| `ccpr milestone add`, `ccpr milestone release` |"
    ) in text
    assert "each with a `released` flag (`false` when the key is missing)" not in text
    assert (
        "| Milestones | `.ccpr-state/milestones.yml`, with a `released` flag | In the tracker, in a multi-version field "
        "(`milestone_field`, default `Fix versions`); `milestone release` sets the released flag of the milestone's value |"
    ) in text


def test_ending_a_run_handbook_lists_milestone_release_in_the_kill_recovery_row():
    text = (DOCS / "handbook" / "ending-a-run.md").read_text(encoding="utf-8")

    assert "| **Kill during `init`, `config write`, `item ...`, `milestone add`, `milestone release`** |" in text
    assert "`milestone add`** |" not in text
