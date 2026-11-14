"""The installed ccpr version against the project's pin and against the version an
open run started under: `runs start` warns when the installed version is newer and
is refused (exit 4) when it is older; a command that acts on an open run is refused
when the installed version is older than the run's, or when the run's recipe or
phase is gone. Read-only commands and `runs abandon` keep working.

Installed versions are fake `ccpr-<version>.dist-info` directories next to the ccpr
copy a subprocess imports from (`fake_installed_ccpr()`); nothing is installed into
the project's `.venv`.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import packaging
import pytest
import yaml

from _cli_engine_test_helpers import (
    ccpr_copy_root,
    ccpr_data_dir_of,
    ccpr_env,
    commit_all,
    copy_src_root,
    fake_installed_ccpr,
    git,
    make_project,
    pin_ccpr_version,
    run_ccpr,
    run_step_done,
)
from ccpr import versioning
from ccpr.engine import runs

ENV = dict(os.environ, CCPR_SESSION_ID="version-test-session")

# Every command that writes the run or acts on its behalf. `status`, `next`, `runs select`,
# `sprint next-item` (read-only), `inbox ...` (no run) and `runs abandon` (the emergency exit)
# are deliberately absent.
REFUSED_FOR_AN_OLDER_ENGINE = [
    ["step", "done", "investigate"],
    ["outcome", "bug"],
    ["gate"],
    ["gate", "--judge", "dod[1]=pass:ok"],
    ["decide", "gate-1", "retry"],
    ["runs", "bind", "EPIC-1"],
    ["sprint", "start"],
]

_SOURCE_URL_OR_INSTALL_COMMAND = re.compile(r"://|git\+|\b(pip|pipx|uv|install)\b")


def _assert_names_no_source_url_or_install_command(text):
    assert not _SOURCE_URL_OR_INSTALL_COMMAND.search(text), text


def _run_files(project_root):
    runs_dir = project_root / ".ccpr-state" / "runs"
    return sorted(path.name for path in runs_dir.rglob("*") if path.is_file()) if runs_dir.exists() else []


def _start_run_under(tmp_path, version):
    """A project with an open `bugfix` run started while `version` was installed."""
    project_root = make_project(tmp_path)
    fake_installed_ccpr(project_root, version)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json", env=ENV)
    assert started.returncode == 0, started.stderr
    return project_root, json.loads(started.stdout)


def test_a_run_records_the_installed_version_and_no_ccpr_ref(tmp_path):
    _, started = _start_run_under(tmp_path, "0.4.1")

    assert started["ccpr_version"] == "0.4.1"
    assert started["ccpr_ref"] is None


def test_the_version_the_subprocess_sees_is_the_fake_dist_info_not_one_from_site_packages(tmp_path):
    project_root = make_project(tmp_path)
    fake_installed_ccpr(project_root, "7.8.9")
    code = (
        "import importlib.metadata as m\n"
        "found = [d for d in m.distributions() if d.metadata['Name'] == 'ccpr']\n"
        "print(m.version('ccpr'), found[0].locate_file(''))\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=str(project_root),
        env=ccpr_env(copy_src_root(project_root)),
    )

    assert result.returncode == 0, result.stderr
    # The fake comes first; an editable install of this repo may follow it in site-packages.
    assert result.stdout.split() == ["7.8.9", str(copy_src_root(project_root))]


# -- runs start against the project's pin ---------------------------------


def test_runs_start_warns_on_stderr_and_starts_when_the_installed_version_is_newer_than_the_pin(tmp_path):
    project_root = make_project(tmp_path)
    fake_installed_ccpr(project_root, "0.4.1")
    pin_ccpr_version(project_root, "0.4.0")

    result = run_ccpr(project_root, "runs", "start", "bugfix", env=ENV)

    assert result.returncode == 0, result.stderr
    assert f"ccpr runs start: warning: {versioning.newer_warning('0.4.0', '0.4.1')}" in result.stderr
    assert "0.4.1" in result.stderr and "0.4.0" in result.stderr
    _assert_names_no_source_url_or_install_command(result.stderr)
    assert len(_run_files(project_root)) == 1


def test_runs_start_is_refused_with_exit_4_when_the_installed_version_is_older_than_the_pin(tmp_path):
    project_root = make_project(tmp_path)
    fake_installed_ccpr(project_root, "0.3.9")
    pin_ccpr_version(project_root, "0.4.0")
    status_before = git(project_root, "status", "--porcelain")
    run_files_before = _run_files(project_root)
    head_before = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "start", "bugfix", env=ENV)

    assert result.returncode == 4, result.stderr
    assert result.stderr == f"ccpr runs: error: {versioning.older_refusal('0.4.0', '0.3.9')}\n"
    assert "0.3.9" in result.stderr and "0.4.0" in result.stderr and "`ccpr config pin-version`" in result.stderr
    assert result.stderr.count("`") == 2  # the one command named, nothing else executable
    _assert_names_no_source_url_or_install_command(result.stderr)
    assert _run_files(project_root) == run_files_before
    assert git(project_root, "status", "--porcelain") == status_before
    assert git(project_root, "rev-parse", "HEAD") == head_before


def _dependencies_without_site_packages(tmp_path):
    """A directory holding only ccpr's runtime dependencies (links to the test
    interpreter's), so a ccpr launched with `python -S` imports them without
    seeing a ccpr installed into site-packages, e.g. this repo's editable install.
    """
    deps = tmp_path / "deps"
    deps.mkdir()
    for module in (packaging, yaml):
        package = Path(module.__file__).parent
        (deps / package.name).symlink_to(package, target_is_directory=True)
    return deps


def test_an_unknown_installed_version_is_older_than_every_pin_and_refuses_the_start(tmp_path):
    project_root = make_project(tmp_path)  # no fake dist-info: the copy has no installed ccpr
    pin_ccpr_version(project_root, "0.1.0")
    pythonpath = os.pathsep.join([str(copy_src_root(project_root)), str(_dependencies_without_site_packages(tmp_path))])
    bare_env = {"PATH": "/usr/bin:/bin", "CCPR_SESSION_ID": "version-test-session", "PYTHONPATH": pythonpath}

    result = subprocess.run(
        [sys.executable, "-S", "-m", "ccpr", "runs", "start", "bugfix"],
        capture_output=True,
        text=True,
        cwd=str(project_root),
        env=bare_env,
    )

    assert result.returncode == 4, result.stderr
    assert versioning.older_refusal("0.1.0", versioning.UNKNOWN_VERSION) in result.stderr
    assert _run_files(project_root) == []


@pytest.mark.parametrize(("installed", "expected_exit"), [("0.4.1", 0), ("0.3.9", 0)])
def test_status_shows_both_versions_and_exits_0_when_they_differ(tmp_path, installed, expected_exit):
    project_root, _ = _start_run_under(tmp_path, "0.4.0")
    fake_installed_ccpr(project_root, installed)
    pin_ccpr_version(project_root, "0.4.0")

    text = run_ccpr(project_root, "status", env=ENV)
    payload = json.loads(run_ccpr(project_root, "status", "--json", env=ENV).stdout)

    assert text.returncode == expected_exit, text.stderr
    assert f"ccpr versions: installed {installed}, expected 0.4.0, run started under 0.4.0" in text.stdout
    assert payload["ccpr_versions"] == {"installed": installed, "expected": "0.4.0", "run": "0.4.0"}
    _assert_names_no_source_url_or_install_command(text.stdout)


def test_status_says_so_when_nothing_is_pinned_and_the_run_has_only_a_ccpr_ref(tmp_path):
    project_root, started = _start_run_under(tmp_path, "0.4.0")
    _rewrite_run_file_with_only_a_ccpr_ref(project_root, started["run"])

    text = run_ccpr(project_root, "status", env=ENV)

    assert text.returncode == 0, text.stderr
    assert "ccpr versions: installed 0.4.0, expected none pinned, run started under not recorded" in text.stdout


# -- commands that act on an open run -------------------------------------


def _older_than_the_run(tmp_path):
    project_root, started = _start_run_under(tmp_path, "0.4.1")
    fake_installed_ccpr(project_root, "0.4.0")
    return project_root, started["run"]


@pytest.mark.parametrize("command", REFUSED_FOR_AN_OLDER_ENGINE, ids=[" ".join(c) for c in REFUSED_FOR_AN_OLDER_ENGINE])
def test_a_run_affecting_command_is_refused_with_exit_4_before_anything_is_written(tmp_path, command):
    project_root, run_id = _older_than_the_run(tmp_path)
    head = git(project_root, "rev-parse", "HEAD")
    status_before = git(project_root, "status", "--porcelain")

    result = run_ccpr(project_root, *command, env=ENV)

    assert result.returncode == 4, result.stderr
    assert (
        f"run {run_id} needs ccpr >= 0.4.1, installed is 0.4.0; "
        f"a human ends it with `ccpr runs abandon {run_id} --reason <why>`"
    ) in result.stderr
    assert "pin-version" not in result.stderr
    _assert_names_no_source_url_or_install_command(result.stderr)
    assert git(project_root, "rev-parse", "HEAD") == head
    assert git(project_root, "status", "--porcelain") == status_before


def test_sprint_run_is_refused_with_exit_4_for_the_run_with_a_sprint_it_would_act_on(tmp_path):
    project_root = make_project(tmp_path)
    fake_installed_ccpr(project_root, "0.4.1")
    started = json.loads(run_ccpr(project_root, "runs", "start", "unattended-loop", "--json", env=ENV).stdout)
    sprint_started = run_ccpr(project_root, "sprint", "start", "--run", started["run"], env=ENV)
    assert sprint_started.returncode == 0, sprint_started.stderr
    fake_installed_ccpr(project_root, "0.4.0")
    head = git(project_root, "rev-parse", "HEAD")
    status_before = git(project_root, "status", "--porcelain")

    result = run_ccpr(project_root, "sprint", "run", env=ENV)

    assert result.returncode == 4, result.stderr
    assert (
        f"run {started['run']} needs ccpr >= 0.4.1, installed is 0.4.0; "
        f"a human ends it with `ccpr runs abandon {started['run']} --reason <why>`"
    ) in result.stderr
    assert "pin-version" not in result.stderr
    _assert_names_no_source_url_or_install_command(result.stderr)
    assert git(project_root, "rev-parse", "HEAD") == head
    assert git(project_root, "status", "--porcelain") == status_before


def test_a_run_affecting_command_keeps_working_when_the_installed_version_is_newer_than_the_run(tmp_path):
    project_root, started = _start_run_under(tmp_path, "0.4.0")
    fake_installed_ccpr(project_root, "0.4.1")

    result = run_step_done(project_root, "investigate")

    assert result.returncode == 0, result.stderr
    assert "older" not in result.stderr
    assert "investigate" in runs.load_run(project_root, started["run"]).steps_done


def test_the_refusal_comes_before_step_outputs_are_stubbed_or_committed(tmp_path):
    project_root, _ = _older_than_the_run(tmp_path)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_step_done(project_root, "investigate")

    assert result.returncode == 4, result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head


def test_the_read_only_commands_and_abandon_keep_working_on_a_mismatch(tmp_path):
    project_root, run_id = _older_than_the_run(tmp_path)

    assert run_ccpr(project_root, "status", env=ENV).returncode == 0
    assert run_ccpr(project_root, "next", env=ENV).returncode == 0
    assert run_ccpr(project_root, "runs", env=ENV).returncode == 0
    assert run_ccpr(project_root, "runs", "select", run_id, env=ENV).returncode == 0
    abandoned = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "older engine", env=ENV)
    assert abandoned.returncode == 0, abandoned.stderr
    assert runs.load_run(project_root, run_id).status == "closed"


def test_a_closed_run_is_not_refused_for_its_version(tmp_path):
    project_root, run_id = _older_than_the_run(tmp_path)
    assert run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", env=ENV).returncode == 0

    result = run_ccpr(project_root, "step", "done", "investigate", "--run", run_id, env=ENV)

    assert result.returncode == 1
    assert "is not open" in result.stderr


def _rewrite_run_file_with_only_a_ccpr_ref(project_root, run_id):
    (path,) = list((project_root / ".ccpr-state" / "runs").rglob(f"{run_id}.md"))
    text = path.read_text(encoding="utf-8")
    path.write_text(
        re.sub(r"^ccpr_version: .*$", "ccpr_ref: 0123456789abcdef0123456789abcdef01234567", text, flags=re.M),
        encoding="utf-8",
    )
    commit_all(project_root, "run file with a ccpr_ref only")


def test_a_run_file_with_only_a_ccpr_ref_skips_the_run_version_check(tmp_path):
    project_root, started = _start_run_under(tmp_path, "0.4.1")
    _rewrite_run_file_with_only_a_ccpr_ref(project_root, started["run"])
    fake_installed_ccpr(project_root, "0.1.0")

    result = run_step_done(project_root, "investigate")

    assert result.returncode == 0, result.stderr


# -- the run's recipe or phase is gone ------------------------------------


def _drop_recipe(root):
    (ccpr_data_dir_of(root) / "recipes" / "bugfix.md").unlink()


def _drop_current_phase(root):
    recipe = ccpr_data_dir_of(root) / "recipes" / "bugfix.md"
    text = recipe.read_text(encoding="utf-8")
    start = text.index("  - use: triage")
    end = text.index("  - use: fix")
    recipe.write_text(text[:start] + text[end:], encoding="utf-8")


@pytest.mark.parametrize("change", [_drop_recipe, _drop_current_phase], ids=["recipe gone", "phase gone"])
@pytest.mark.parametrize("command", [["next"], ["step", "done", "investigate"], ["gate"]], ids=lambda c: " ".join(c))
def test_a_run_whose_recipe_or_phase_is_gone_is_refused_with_exit_4_at_the_same_version(tmp_path, command, change):
    project_root, _ = _start_run_under(tmp_path, "0.4.0")
    change(ccpr_copy_root(project_root))
    status_before = git(project_root, "status", "--porcelain")

    result = run_ccpr(project_root, *command, env=ENV)

    assert result.returncode == 4, result.stderr
    assert "no longer has the" in result.stderr
    assert "installed ccpr 0.4.0" in result.stderr and "started under ccpr 0.4.0" in result.stderr
    _assert_names_no_source_url_or_install_command(result.stderr)
    assert git(project_root, "status", "--porcelain") == status_before


def test_a_gone_recipe_names_the_way_out_with_a_recipe_placeholder_not_the_missing_recipe(tmp_path):
    project_root, started = _start_run_under(tmp_path, "0.4.0")
    _drop_recipe(ccpr_copy_root(project_root))

    result = run_ccpr(project_root, "next", env=ENV)

    assert result.returncode == 4, result.stderr
    assert f"ends it with `ccpr runs abandon {started['run']} --reason <why>`" in result.stderr
    assert "--at-phase <phase>" in result.stderr
    assert "runs start <recipe>" in result.stderr
    assert "runs start bugfix" not in result.stderr


def test_the_way_out_of_a_run_with_a_work_item_restarts_it_on_the_same_item(tmp_path):
    project_root = make_project(tmp_path)
    fake_installed_ccpr(project_root, "0.4.0")
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    item = json.loads(added.stdout)["fields"]["id"]
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item, env=ENV)
    assert started.returncode == 0, started.stderr
    _drop_recipe(ccpr_copy_root(project_root))

    result = run_ccpr(project_root, "next", env=ENV)

    assert result.returncode == 4, result.stderr
    assert f"ccpr runs start <recipe> --work-item {item} --at-phase <phase> --reason <why>" in result.stderr


def test_a_gone_phase_names_the_way_out_with_the_recipe_to_start_again(tmp_path):
    project_root, started = _start_run_under(tmp_path, "0.4.0")
    _drop_current_phase(ccpr_copy_root(project_root))

    result = run_ccpr(project_root, "next", env=ENV)

    assert result.returncode == 4, result.stderr
    assert f"runs abandon {started['run']}" in result.stderr
    assert "runs start bugfix" in result.stderr
    assert "--at-phase <phase>" in result.stderr


@pytest.mark.parametrize("change", [_drop_recipe, _drop_current_phase], ids=["recipe gone", "phase gone"])
def test_status_only_shows_a_run_whose_recipe_or_phase_is_gone(tmp_path, change):
    project_root, _ = _start_run_under(tmp_path, "0.4.0")
    change(ccpr_copy_root(project_root))

    text = run_ccpr(project_root, "status", env=ENV)
    payload = json.loads(run_ccpr(project_root, "status", "--json", env=ENV).stdout)

    assert text.returncode == 0, text.stderr
    assert "next: unavailable (the installed ccpr 0.4.0 no longer has the" in text.stdout
    assert payload["next_action"] is None
    assert "no longer has the" in payload["unavailable"]


def test_an_abandoned_run_with_a_gone_recipe_is_still_abandoned(tmp_path):
    project_root, started = _start_run_under(tmp_path, "0.4.0")
    _drop_recipe(ccpr_copy_root(project_root))

    result = run_ccpr(project_root, "runs", "abandon", started["run"], "--reason", "gone", env=ENV)

    assert result.returncode == 0, result.stderr
