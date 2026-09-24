"""Tests for `ccpr.install.layout` -- state directory scaffolding."""

from ccpr.install.layout import DIRECTORIES, ensure_layout


def test_fresh_project_creates_all_directories_with_gitkeep(tmp_path):
    result = ensure_layout(tmp_path)

    for rel in DIRECTORIES:
        dir_path = tmp_path / rel
        assert dir_path.is_dir()
        assert (dir_path / ".gitkeep").is_file()

    assert sorted(result.created) == sorted(DIRECTORIES)
    assert result.unchanged == []


def test_second_run_is_idempotent_and_reports_unchanged(tmp_path):
    ensure_layout(tmp_path)

    result = ensure_layout(tmp_path)

    assert result.created == []
    assert sorted(result.unchanged) == sorted(DIRECTORIES)


def test_existing_directory_without_gitkeep_gets_one_added(tmp_path):
    partial = tmp_path / DIRECTORIES[0]
    partial.mkdir(parents=True)

    result = ensure_layout(tmp_path)

    assert (partial / ".gitkeep").is_file()
    assert DIRECTORIES[0] in result.created
