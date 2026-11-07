"""`ccpr check .ccpr-state/inbox/entries` says why an entry file is invalid.

The inbox messages send the human here, so the command must report every file the
inbox treats as invalid (`ccpr.engine.inbox`), naming the file and the reason, and
never hang on a FIFO. Runs through the real command on throwaway projects.
"""

import subprocess

import pytest
from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, ccpr_argv, launch_kwargs, make_project
from _inbox_entry_states import ENTRIES, NAME, STATE_PARAMS, damage, restore_permissions, valid_text

CHECK_TIMEOUT_SECONDS = 30


@pytest.fixture
def entries_dir(tmp_path):
    project_root = make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)
    directory = project_root / ENTRIES
    directory.mkdir(parents=True)
    yield directory
    restore_permissions(directory)


def _check(entries_dir, *paths):
    project_root = entries_dir.parents[2]
    return subprocess.run(
        ccpr_argv("check", *(paths or (ENTRIES,))),
        capture_output=True,
        text=True,
        timeout=CHECK_TIMEOUT_SECONDS,
        **launch_kwargs(project_root),
    )


@pytest.mark.parametrize("state", STATE_PARAMS)
def test_check_names_the_invalid_entry_file_and_the_reason_and_exits_1(entries_dir, tmp_path, state):
    relative = damage(entries_dir, state, tmp_path)

    result = _check(entries_dir)

    assert result.returncode == 1
    reported = [line for line in result.stdout.splitlines() if line.startswith(relative)]
    assert len(reported) == 1, result.stdout
    assert state.reason in reported[0]


@pytest.mark.parametrize("mode", [0o444, 0o644])
def test_check_passes_a_valid_entry_file_whatever_its_write_permission(entries_dir, mode):
    path = entries_dir / f"{NAME}.md"
    path.write_text(valid_text(), encoding="utf-8")
    path.chmod(mode)

    result = _check(entries_dir)

    assert (result.returncode, result.stdout) == (0, "1 file(s) checked, 0 error(s)\n")


def test_check_does_not_require_a_fingerprint_of_a_file_in_incoming(entries_dir):
    incoming = entries_dir.parent / "incoming"
    incoming.mkdir()
    (incoming / "pending.md").write_text(valid_text().replace(f"fingerprint: {NAME}\n", ""), encoding="utf-8")

    result = _check(entries_dir, ".ccpr-state/inbox/incoming")

    assert (result.returncode, result.stdout) == (0, "1 file(s) checked, 0 error(s)\n")


def test_check_of_a_single_entry_file_applies_the_same_rule(entries_dir):
    (entries_dir / f"{NAME}.md").write_text(valid_text("aaaaaaaaaaaaaaaa"), encoding="utf-8")

    result = _check(entries_dir, f"{ENTRIES}/{NAME}.md")

    assert result.returncode == 1
    assert "fingerprint: must equal the file name" in result.stdout


def test_check_ignores_names_that_are_not_md_files(entries_dir):
    (entries_dir / ".gitkeep").write_text("", encoding="utf-8")
    (entries_dir / "notes.txt").write_text("x", encoding="utf-8")
    (entries_dir / f"{NAME}.md.reason").write_text("x", encoding="utf-8")

    result = _check(entries_dir)

    assert result.returncode == 3
