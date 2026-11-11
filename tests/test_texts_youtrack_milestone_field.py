"""Pins the text sentences about the youtrack `milestone_field` and the missing-field checks.

Every row is one claim, found exactly once in a whitespace-normalised shipped or handbook file.
The behaviour behind each claim:

- `milestone_field` is a `youtrack` config key, default `Fix versions`:
  test_schema_config.py::test_youtrack_config_milestone_field_defaults_to_fix_versions_and_is_configurable
- it is left out of the written file while it is the default:
  test_commands_config_cmd.py::test_render_config_yaml_leaves_milestone_field_out_while_it_has_its_default
  test_commands_config_cmd.py::test_render_config_yaml_keeps_a_custom_milestone_field
- the health check does not fail on a missing milestone or sprint field:
  test_engine_workitems_youtrack.py::test_health_check_stays_ok_and_names_a_missing_milestone_field_with_its_config_key
  test_engine_workitems_youtrack.py::test_health_check_stays_ok_and_names_a_missing_sprint_field_with_its_config_key
- a milestone command fails and names `milestone_field`:
  test_engine_workitems_youtrack.py::test_a_missing_milestone_field_error_names_the_config_key
- a missing Type, State or Priority fails the health check, naming every missing one:
  test_engine_workitems_youtrack.py::test_health_check_fails_naming_every_missing_required_field_with_the_hint_to_add_it
- the `ccpr init` self-test: a missing required field fails, a missing milestone or sprint field warns with its key:
  test_install_self_test.py::test_youtrack_project_without_a_required_field_is_a_fail_naming_it
  test_install_self_test.py::test_youtrack_project_without_the_milestone_field_is_a_warn_naming_the_config_key
  test_install_self_test.py::test_youtrack_project_without_the_sprint_field_is_a_warn_naming_the_config_key
- a refused field listing (HTTP 401 or 403) is ok in the health check and a warn in the self-test, both saying the
  fields were not checked; another listing failure still fails:
  test_engine_workitems_youtrack.py::test_health_check_stays_ok_and_says_the_fields_were_not_checked_when_the_listing_is_refused
  test_engine_workitems_youtrack.py::test_health_check_still_fails_when_the_field_listing_is_not_found
  test_engine_workitems_youtrack.py::test_health_check_still_fails_when_the_field_listing_has_a_bad_shape
  test_install_self_test.py::test_youtrack_field_listing_refused_for_lack_of_permission_is_a_warn
  test_install_self_test.py::test_youtrack_field_listing_that_is_not_found_is_a_fail
- an older ccpr rejects a config with a custom `milestone_field` (an unknown field), and the default is left out so
  other configs stay readable:
  test_schema_loader.py::test_unknown_field_is_reported_with_field_path
  test_commands_config_cmd.py::test_render_config_yaml_keeps_a_custom_milestone_field
- milestones are not mapped onto `Sprints`: the provider reads and writes only the configured milestone field,
  test_engine_workitems_youtrack.py::test_the_milestone_field_name_comes_from_the_config_when_reading
"""

import re
from pathlib import Path

import pytest

from ccpr.paths import data_root

DOCS = Path(__file__).resolve().parent.parent / "docs" / "handbook"
DATA = data_root()

SETUP_HANDBOOK = DOCS / "recipes" / "project-setup.md"
SETUP_ASK = DATA / "phases" / "setup" / "ask.md"
SETUP_WRITE = DATA / "phases" / "setup" / "write.md"
SETUP_RECIPE = DATA / "recipes" / "project-setup.md"

CLAIMS = [
    (
        DOCS / "commands.md",
        "`youtrack` needs a resolvable token, a request that succeeds and a project with the custom fields `Type`, `State` and `Priority`;",
    ),
    (
        DOCS / "commands.md",
        "a missing milestone or sprint field is only a warning that names `milestone_field` or `sprint_field`;",
    ),
    (SETUP_HANDBOOK, "The milestone field is `Fix versions`."),
    (SETUP_HANDBOOK, "If your project's field has another name, set `milestone_field` in the `youtrack` block;"),
    (SETUP_HANDBOOK, "it is left out of the written file while it is `Fix versions`."),
    (
        DOCS / "commands.md",
        "a token that may not list the project's custom fields makes that check a warning that says the fields were not checked;",
    ),
    (SETUP_HANDBOOK, "- **A token that may not list the project's custom fields does not fail the `check` step.**"),
    (
        SETUP_HANDBOOK,
        "The provider health check stays ok and the `ccpr init` self-test warns, both saying the fields were not checked; any other failure of the listing still fails.",
    ),
    (
        SETUP_HANDBOOK,
        "A project without the field (a project from YouTrack's Scrum template has `Sprints` instead) is named by the health check and the `ccpr init` self-test, which do not fail on it;",
    ),
    (SETUP_HANDBOOK, "a milestone command fails and names `milestone_field`."),
    (SETUP_HANDBOOK, "A config with a custom `milestone_field` is rejected by ccpr older than 0.5.2."),
    (SETUP_HANDBOOK, "Milestones are not mapped onto `Sprints`."),
    (SETUP_HANDBOOK, "`engine` lets ccpr create a new milestone value itself and needs project-admin rights,"),
    (SETUP_HANDBOOK, "- **A project without `Type`, `State` or `Priority` fails the `check` step.**"),
    (
        SETUP_HANDBOOK,
        "The provider health check and the `ccpr init` self-test name every missing field; add it in the tracker.",
    ),
    (SETUP_ASK, "`milestone_mode`, `milestone_field` and `sprint_field`, never the token source."),
    (SETUP_ASK, "may create a new milestone value itself; needs project-admin rights)"),
    (
        SETUP_ASK,
        "Ask for `milestone_field` only when the project's milestone field is not named `Fix versions`, and leave it out of the answers otherwise.",
    ),
    (SETUP_WRITE, "# milestone_field: Releases # only when the project's field is not `Fix versions`"),
    (SETUP_RECIPE, "`project`, the maps, `milestone_mode`, `milestone_field` and `sprint_field`, never a token"),
]


def _normalised(path):
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path, phrase", CLAIMS, ids=[f"{i:02d}" for i in range(len(CLAIMS))])
def test_the_sentence_is_in_the_text_exactly_once(path, phrase):
    assert _normalised(path).count(phrase) == 1


def test_the_old_wording_about_a_new_fix_version_is_gone_from_the_setup_texts():
    for path in (SETUP_HANDBOOK, SETUP_ASK):
        assert "create a new Fix version" not in _normalised(path)
