"""`ccpr check` (no paths) also reports errors from the project's `.ccpr-custom/`
and from the directories named in `recipe_sources`, and does not count their
files in `N file(s) checked`. Each test works in a throwaway git project that
is also the working directory.
"""

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo

INVALID_RECIPE = "---\nid: broken\n---\nBody.\n"
INVALID_PHASE_MANIFEST = "---\nid: broken\n---\nBody.\n"
CONFIG_WITH_SHARED_SOURCE = (
    "version: 1\nwork_items:\n  provider: files\ncompanion_level: step\nrecipe_sources:\n  - shared\n"
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    return root


def _write(project, rel, text):
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _checked_count(out):
    return int(out.splitlines()[-1].split(" file(s) checked")[0])


def test_check_reports_an_invalid_recipe_in_a_recipe_sources_directory(project, capsys):
    _write(project, "ccpr.config.yml", CONFIG_WITH_SHARED_SOURCE)
    _write(project, "shared/recipes/broken.md", INVALID_RECIPE)

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert f"{project}/shared/recipes/broken.md: title: missing required field" in out.splitlines()


def test_check_reports_an_invalid_recipe_in_the_project_ccpr_local(project, capsys):
    _write(project, ".ccpr-custom/recipes/broken.md", INVALID_RECIPE)

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert f"{project}/.ccpr-custom/recipes/broken.md: title: missing required field" in out.splitlines()


def test_check_does_not_count_the_files_of_ccpr_local_and_recipe_sources(project, capsys):
    cli.main(["check"])
    baseline = _checked_count(capsys.readouterr().out)
    _write(project, "ccpr.config.yml", CONFIG_WITH_SHARED_SOURCE)
    _write(project, "shared/recipes/broken.md", INVALID_RECIPE)
    _write(project, ".ccpr-custom/recipes/broken.md", INVALID_RECIPE)

    cli.main(["check"])

    assert _checked_count(capsys.readouterr().out) == baseline


def test_check_help_names_ccpr_local_and_recipe_sources_and_the_count_rule(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "1000")
    with pytest.raises(SystemExit) as stop:
        cli.main(["check", "--help"])

    help_text = " ".join(capsys.readouterr().out.split())
    assert stop.value.code == 0
    assert "`.ccpr-custom`" in help_text
    assert "`recipe_sources`" in help_text
    assert "not counted" in help_text


def test_check_help_ties_cross_checks_to_the_files_provider_and_the_not_counted_clause_to_the_resolver_sources(
    capsys, monkeypatch
):
    monkeypatch.setenv("COLUMNS", "1000")
    with pytest.raises(SystemExit) as stop:
        cli.main(["check", "--help"])

    help_text = " ".join(capsys.readouterr().out.split())
    assert stop.value.code == 0
    assert "which the `files` provider writes (with their cross-checks)" in help_text
    assert "whose files (only these) are not counted in `N file(s) checked`" in help_text


def test_check_help_names_the_own_agents_directory_as_checked_and_not_counted(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "1000")
    with pytest.raises(SystemExit) as stop:
        cli.main(["check", "--help"])

    help_text = " ".join(capsys.readouterr().out.split())
    assert stop.value.code == 0
    assert (
        "the project's own regulatory packs in `.ccpr-custom/regulatory/` and own agents in "
        "`.ccpr-custom/agents/`, whose files are not counted either" in help_text
    )


def test_check_help_names_the_directory_of_the_work_item_files_and_the_files_provider(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "1000")
    with pytest.raises(SystemExit) as stop:
        cli.main(["check", "--help"])

    help_text = " ".join(capsys.readouterr().out.split())
    assert stop.value.code == 0
    assert "the project's work-item files in `.ccpr-state/workitems/`, which the `files` provider writes" in help_text


def test_check_reports_an_invalid_phase_manifest_in_the_project_ccpr_local(project, capsys):
    _write(project, ".ccpr-custom/phases/broken/manifest.md", INVALID_PHASE_MANIFEST)

    exit_code = cli.main(["check"])

    out = capsys.readouterr().out
    assert exit_code == 1
    assert f"{project}/.ccpr-custom/phases/broken/manifest.md: title: missing required field" in out.splitlines()
