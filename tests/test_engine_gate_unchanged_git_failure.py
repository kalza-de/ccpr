"""A git failure while comparing against the base fails the `unchanged`
and `read-only` criteria closed instead of escaping the gate.
"""

from types import SimpleNamespace

import pytest

from ccpr.engine import gate

from _engine_test_helpers import commit_all, init_repo

UNKNOWN_BASE = "0" * 40


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.mark.parametrize("criterion_type", ["unchanged", "read-only"])
def test_unknown_base_gives_an_error_result_not_a_pass(project, criterion_type):
    result = gate._evaluate_unchanged("c", criterion_type, UNKNOWN_BASE, ["."], project)

    assert result.status == "error"
    assert result.type == criterion_type
    assert result.detail


def test_read_only_check_with_an_unusable_baseline_gives_an_error_result(project):
    run_state = SimpleNamespace(
        phase="review", read_only_baseline=SimpleNamespace(phase="review", tree=UNKNOWN_BASE)
    )

    result = gate._evaluate_read_only(run_state, project)

    assert result.status == "error"


def test_default_check_with_an_unusable_base_gives_an_error_result(project):
    run_state = SimpleNamespace(iteration_base=None, iteration_content_base=UNKNOWN_BASE)
    entry = SimpleNamespace(manifest=SimpleNamespace(may_change=()))

    result = gate._evaluate_default_unchanged(run_state, entry, project)

    assert result.status == "error"


def _raise_os_error(*args, **kwargs):
    raise OSError(28, "No space left on device")


@pytest.mark.parametrize("criterion_type", ["unchanged", "read-only"])
def test_a_filesystem_failure_while_hashing_the_tree_gives_an_error_result(project, monkeypatch, criterion_type):
    monkeypatch.setattr("ccpr.engine.readonly.shutil.copyfile", _raise_os_error)

    result = gate._evaluate_unchanged("c", criterion_type, "HEAD", ["."], project)

    assert result.status == "error"
    assert result.type == criterion_type


def test_an_unexpected_failure_gives_an_error_result(project, monkeypatch):
    monkeypatch.setattr("ccpr.engine.readonly.changed_paths", lambda *a, **k: 1 / 0)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    assert result.status == "error"


def test_the_error_detail_of_a_git_failure_names_no_absolute_path(project):
    result = gate._evaluate_unchanged("c", "unchanged", UNKNOWN_BASE, ["."], project)

    assert result.status == "error"
    assert str(project) not in result.detail
    assert str(project.parent) not in result.detail
    assert "git" in result.detail


def test_the_error_detail_of_a_filesystem_failure_names_no_absolute_path(project, monkeypatch):
    def fail_with_path(*args, **kwargs):
        raise OSError(13, "Permission denied", str(project / "somewhere" / "index"))

    monkeypatch.setattr("ccpr.engine.readonly.shutil.copyfile", fail_with_path)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    assert str(project) not in result.detail
    assert "Permission denied" in result.detail


def _fail_copyfile_with(path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError(13, "Permission denied", str(path))

    monkeypatch.setattr("ccpr.engine.readonly.shutil.copyfile", fail)


def test_a_path_with_a_space_under_the_home_directory_leaves_no_user_name_or_tail(project, tmp_path, monkeypatch):
    home = tmp_path / "olivia-home"
    monkeypatch.setenv("HOME", str(home))
    _fail_copyfile_with(home / "My Documents" / "secret notes.txt", monkeypatch)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    assert "olivia" not in result.detail
    assert str(home) not in result.detail
    assert "Documents" not in result.detail
    assert "notes.txt" not in result.detail
    assert "Permission denied" in result.detail


def test_a_project_root_containing_a_space_leaves_no_fragment_of_it(tmp_path, monkeypatch):
    root = tmp_path / "olivia work" / "my project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    _fail_copyfile_with(root / "somewhere" / "index", monkeypatch)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], root)

    assert "olivia" not in result.detail
    assert "project" not in result.detail
    assert "Permission denied" in result.detail


def test_a_keyboard_interrupt_is_not_swallowed(project, monkeypatch):
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("ccpr.engine.readonly.changed_paths", interrupt)

    with pytest.raises(KeyboardInterrupt):
        gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)


def _fail_comparison_naming(path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError(13, "Permission denied", str(path))

    monkeypatch.setattr("ccpr.engine.readonly.changed_paths", fail)


def _assert_error_without_private_paths(result, *paths):
    assert result.status == "error"
    assert result.detail
    for path in paths:
        assert str(path) not in result.detail


def test_an_undeterminable_home_directory_still_gives_an_error_result(project, tmp_path, monkeypatch):
    def no_home(*args, **kwargs):
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr("pathlib.Path.home", no_home)
    _fail_comparison_naming(tmp_path / "elsewhere" / "file", monkeypatch)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    _assert_error_without_private_paths(result, project, tmp_path)
    assert "Permission denied" in result.detail


def test_an_undeterminable_temp_directory_still_gives_an_error_result(project, monkeypatch):
    def no_temp():
        raise FileNotFoundError("No usable temporary directory found")

    monkeypatch.setattr("tempfile.gettempdir", no_temp)
    _fail_comparison_naming(project / "somewhere" / "index", monkeypatch)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    _assert_error_without_private_paths(result, project)
    assert "Permission denied" in result.detail


def test_a_path_that_cannot_be_resolved_still_gives_an_error_result(project, monkeypatch):
    _fail_comparison_naming(project / "somewhere" / "index", monkeypatch)

    def cannot_resolve(self, *args, **kwargs):
        raise OSError(40, "Too many levels of symbolic links")

    monkeypatch.setattr("pathlib.Path.resolve", cannot_resolve)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    _assert_error_without_private_paths(result, project)
    assert "Permission denied" in result.detail


def test_a_failing_detail_construction_gives_a_fixed_path_free_error_detail(project, monkeypatch):
    _fail_comparison_naming(project / "somewhere" / "index", monkeypatch)

    def broken(*args, **kwargs):
        raise ValueError(f"broken near {project}")

    monkeypatch.setattr(gate, "_without_absolute_paths", broken)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    _assert_error_without_private_paths(result, project)
    assert "PermissionError" in result.detail
    assert "ValueError" not in result.detail
