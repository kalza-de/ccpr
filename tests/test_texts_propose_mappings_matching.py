"""Pins the texts that say how `ccpr config propose-mappings` matches and what it warns about.

Each claim names the behaviour test that backs it:

- normalised name match, `in-progress` = `In Progress`:
  test_engine_workitems_youtrack.py::test_propose_mappings_matches_names_ignoring_hyphen_space_underscore_and_case
- ASCII names only:
  test_engine_workitems_youtrack.py::test_propose_mappings_reports_the_tracker_values_it_did_not_place
- two tracker values with one normalised name are both unplaced:
  test_engine_workitems_youtrack.py::test_propose_mappings_places_neither_of_two_tracker_values_with_the_same_normalised_name
- default values, only when the tracker has them, several become a list:
  test_engine_workitems_youtrack.py::test_propose_mappings_adds_the_default_priority_values_the_tracker_has
  test_engine_workitems_youtrack.py::test_propose_mappings_adds_the_default_state_values_the_tracker_has
  test_engine_workitems_youtrack.py::test_propose_mappings_adds_the_default_type_values_the_tracker_has_in_table_order
  test_engine_workitems_youtrack.py::test_propose_mappings_does_not_propose_a_default_the_tracker_lacks
- default guesses comment line:
  test_commands_config_cmd.py::test_propose_mappings_names_the_entries_that_came_from_the_default_table
- warning in stdout and on stderr, only when a value is unplaced:
  test_commands_config_cmd.py::test_propose_mappings_warns_in_stdout_and_stderr_when_a_tracker_value_is_unplaced
  test_commands_config_cmd.py::test_propose_mappings_prints_no_warning_when_every_tracker_value_is_placed
- the `warning:` line and the `using ... for ...` line go to stderr, so only stdout is the answers file:
  test_commands_config_cmd.py::test_propose_mappings_warns_in_stdout_and_stderr_when_a_tracker_value_is_unplaced
  test_commands_config_cmd.py::test_propose_mappings_states_the_binding_on_stderr_before_asking_the_tracker
- `resolved` never proposed:
  test_engine_workitems_youtrack.py::test_propose_mappings_never_places_resolved_it_is_mapped_on_purpose
"""

from pathlib import Path

from ccpr.paths import data_root

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = ROOT / "docs" / "handbook" / "commands.md"
RECIPE = ROOT / "docs" / "handbook" / "recipes" / "project-setup.md"
ASK = data_root() / "phases" / "setup" / "ask.md"
WRITE = data_root() / "phases" / "setup" / "write.md"


def _flat(path, start, end):
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    return " ".join(text[begin : text.index(end, begin)].split())


def _commands_section():
    return _flat(COMMANDS, "### `ccpr config propose-mappings`", "### `ccpr config pin-version`")


def test_handbook_says_names_match_ignoring_case_hyphen_space_and_underscore():
    section = _commands_section()

    assert "matches the tracker value of the same name, ignoring case, hyphen, space and underscore" in section
    assert "(ASCII names only)" in section
    assert "`in-progress` matches `In Progress`" in section
    assert "Only exact" not in section


def test_handbook_says_a_name_collision_places_neither_value():
    section = _commands_section()

    assert (
        "When two tracker values have the same normalised name, neither is proposed and both are listed as unplaced."
        in section
    )


def test_handbook_lists_the_default_values_and_when_they_apply():
    section = _commands_section()

    assert "adds default values of a YouTrack project, only when the tracker has them" in section
    assert "`critical` Show-stopper, `high` Major, `medium` Normal, `low` Minor" in section
    assert "`open` Backlog, `wont-do` Cancelled" in section
    assert "`story` Feature, `bug` Cosmetics, Exception, Usability Problem and Performance Problem" in section
    assert "A ccpr value with several tracker values becomes a list." in section
    assert "A comment line starting `# default guesses, check them:` names these entries." in section


def test_handbook_says_unplaced_values_are_listed_and_warned_about():
    section = _commands_section()

    assert "Unmatched ccpr values are left out and unplaced tracker values are listed as comment lines." in section
    assert (
        "When any tracker value stays unplaced, a `# warning:` comment line and a `warning:` line on stderr" in section
    )
    assert (
        "say that every tracker value must be mapped, or reading an item that has an unmapped value fails." in section
    )


def test_handbook_says_the_warning_and_using_line_go_to_stderr_so_only_stdout_is_the_answers_file():
    section = _commands_section()

    assert "The `warning:` line and the `using ... for ...` line go to stderr" in section
    assert "so only stdout belongs in the answers file" in section
    assert "`2>&1` would mix them in" in section


def test_handbook_still_says_resolved_is_never_proposed():
    assert "It never proposes `resolved`" in _commands_section()


def test_setup_recipe_says_how_the_proposal_matches_and_warns():
    text = _flat(RECIPE, "The proposal matches names", "Details:")

    assert "ignoring case, hyphen, space and underscore (`In Progress` matches `in-progress`)" in text
    assert "adds YouTrack's default values when the tracker has them" in text
    assert "these are marked as default guesses to check" in text
    assert "`Won't fix` does not match `wont-do`" in text
    assert "a value such as `Parked` has no counterpart" in text
    assert "Every tracker value must be mapped, or reading an item that has an unmapped value fails" in text
    assert "so the command warns about each unplaced one" in text
    assert "It never proposes `resolved`" in text
    assert "only exact names" not in text


def test_ask_step_says_how_the_proposal_matches_and_what_it_warns():
    text = _flat(ASK, "confirmed maps. Here, record", "makes the command fail naming the field")

    assert "Here, record `instance`, the base URL for the credentials file, `project`, the token source" in text
    assert "and `milestone_mode` (asked in part 1)" in text
    assert "the maps wait for that proposal, so the human does not type out all fourteen values by hand" in text
    assert "by an ASCII name equal ignoring case, hyphen, space and underscore" in text
    assert "then adds the YouTrack default values the tracker has" in text
    assert "marks them as default guesses to check" in text
    assert "a ccpr value with no match is left out" in text
    assert "(`ready` is proposed on a name match; `resolved` is never proposed" in text
    assert "lists them as `#` comment lines and warns that every tracker value must be mapped" in text
    assert "or reading an item that has an unmapped value fails" in text
    assert "exact" not in text
    assert "not guessed" not in text


def test_write_step_says_how_the_proposal_matches():
    text = _flat(WRITE, "b. Run `ccpr config propose-mappings", "c. Add the confirmed maps")

    assert "ASCII name matches ignoring case, hyphen, space and underscore, plus marked default guesses" in text
    assert "an unmatched ccpr value is left out" in text
    assert "exact" not in text
