"""Tests for `ccpr.setup.detect` (IC-29): deterministic, local,
network-free project detection backing `ccpr config detect` and the
`project-setup` recipe's `detect` step.
"""

import dataclasses
import json
import os
import subprocess

import pytest

from conftest import COMMON_TOOLS
from ccpr.setup.detect import _resolve_suggestion, detect


@pytest.fixture(autouse=True)
def _common_tools_on_path(fake_tools):
    fake_tools.install(*COMMON_TOOLS)


def _git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    return root


def _commit(root, message="initial"):
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message, "--allow-empty")


def test_detects_python_project_via_pyproject_toml(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert "python" in result.languages
    assert result.suggested_commands["tests"] == "pytest -q"
    assert result.suggested_commands["lint"] == "ruff check ."


def test_detects_node_project_and_react_framework(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "x", "dependencies": {"react": "^18.0.0"}}), encoding="utf-8"
    )
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.languages == ["node"]
    assert "react" in result.frameworks
    assert result.suggested_commands["tests"] == "npm test"


def test_node_project_without_recognised_framework_deps_has_no_frameworks(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "package.json").write_text(json.dumps({"name": "x"}), encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.frameworks == []


def test_node_project_with_malformed_package_json_does_not_crash(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "package.json").write_text("{not valid json", encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.languages == ["node"]
    assert result.frameworks == []


def test_detects_go_project_via_go_mod(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "go.mod").write_text("module example.com/x\n\ngo 1.21\n", encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.languages == ["go"]
    assert result.suggested_commands["tests"] == "go test ./..."


def test_detects_mixed_language_project_and_prefers_first_marker_table_language(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    (tmp_path / "go.mod").write_text("module example.com/x\n\ngo 1.21\n", encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.languages == ["python", "go"]
    # python is earlier in the marker table -- its "tests" suggestion wins
    # the shared "tests" command slot; the ask step lets a human override.
    assert result.suggested_commands["tests"] == "pytest -q"


def test_no_recognised_markers_yields_empty_languages_and_commands(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.languages == []
    assert result.suggested_commands == {}


def test_git_host_detected_as_github_from_remote_url(tmp_path):
    _init_repo(tmp_path)
    _git(tmp_path, "remote", "add", "origin", "https://github.com/example/repo.git")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.git_remote_url == "https://github.com/example/repo.git"
    assert result.git_host == "github"


def test_git_remote_url_strips_embedded_credentials_from_an_https_url(tmp_path):
    # CI systems commonly embed a short-lived push token directly in the
    # origin URL (e.g. GitLab CI's gitlab-ci-token:<token>@..., GitHub
    # Actions' x-access-token:<token>@...). `ccpr config detect` prints
    # this field verbatim (plain text and --json) -- a raw token must
    # never reach that output.
    _init_repo(tmp_path)
    _git(tmp_path, "remote", "add", "origin", "https://gitlab-ci-token:s3cr3t-token@gitlab.com/example/repo.git")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert "s3cr3t-token" not in result.git_remote_url
    assert result.git_remote_url == "https://gitlab.com/example/repo.git"
    assert result.git_host == "gitlab"


def test_git_remote_url_keeps_the_ssh_user_which_is_not_a_secret(tmp_path):
    _init_repo(tmp_path)
    _git(tmp_path, "remote", "add", "origin", "git@gitlab.com:example/repo.git")
    _commit(tmp_path)

    result = detect(tmp_path)

    # The scp-like SSH form's "git@" is a fixed, non-secret username
    # (the ssh service account), not user-supplied credentials -- must
    # be preserved so the URL still resolves/reads as expected.
    assert result.git_remote_url == "git@gitlab.com:example/repo.git"


def test_git_host_detected_as_gitlab_from_remote_url(tmp_path):
    _init_repo(tmp_path)
    _git(tmp_path, "remote", "add", "origin", "git@gitlab.com:example/repo.git")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.git_host == "gitlab"


def test_git_host_detected_as_forgejo_gitea_from_remote_url(tmp_path):
    _init_repo(tmp_path)
    _git(tmp_path, "remote", "add", "origin", "https://git.example.internal/example/repo.git")
    _git(tmp_path, "remote", "set-url", "origin", "https://gitea.example.internal/example/repo.git")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.git_host == "forgejo-gitea"


def test_git_host_is_other_for_an_unrecognised_but_present_remote(tmp_path):
    _init_repo(tmp_path)
    _git(tmp_path, "remote", "add", "origin", "https://code.example.com/example/repo.git")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.git_host == "other"


def test_git_host_is_unknown_without_a_remote(tmp_path):
    _init_repo(tmp_path)
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.git_remote_url is None
    assert result.git_host == "unknown"


def test_greenfield_repo_with_no_commits_and_no_source_markers(tmp_path):
    _init_repo(tmp_path)

    result = detect(tmp_path)

    assert result.commit_count == 0
    assert result.is_greenfield is True


def test_existing_project_with_commits_and_markers_is_not_greenfield(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    _commit(tmp_path, "one")
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    _commit(tmp_path, "two")

    result = detect(tmp_path)

    assert result.commit_count == 2
    assert result.is_greenfield is False


def test_docs_dir_detection(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "docs").mkdir()
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.has_docs_dir is True


def test_no_docs_dir(tmp_path):
    _init_repo(tmp_path)
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.has_docs_dir is False


def test_existing_config_flag_reflects_a_present_ccpr_config_yml(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "ccpr.config.yml").write_text("version: 1\n", encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.existing_config is True


def test_no_config_file_means_existing_config_is_false(tmp_path):
    _init_repo(tmp_path)
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.existing_config is False


def test_detection_result_is_json_serialisable(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    _commit(tmp_path)

    result = detect(tmp_path)

    # Must not raise -- every field is a JSON-safe plain value.
    json.dumps(dataclasses.asdict(result))


# ------------------------------------------------- extension fallback


def _touch(root, relative, text="x = 1\n"):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_python_files_without_a_manifest_are_detected_and_get_unittest(tmp_path):
    _init_repo(tmp_path)
    _touch(tmp_path, "app/main.py")
    _touch(tmp_path, "tests/test_main.py", "import unittest\n")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.languages == ["python"]
    assert result.suggested_commands["tests"] == "python3 -m unittest"
    assert result.is_greenfield is False


def test_source_files_in_a_directory_that_is_not_a_repo_are_detected(tmp_path):
    _touch(tmp_path, "src/main.go", "package main\n")

    assert detect(tmp_path).languages == ["go"]


def test_untracked_source_files_in_a_repo_without_commits_count_as_existing_code(tmp_path):
    _init_repo(tmp_path)
    _touch(tmp_path, "main.py")

    result = detect(tmp_path)

    assert result.languages == ["python"]
    assert result.is_greenfield is False


def test_a_manifest_marker_wins_over_the_extension_scan_for_that_language(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    _touch(tmp_path, "main.py")
    _touch(tmp_path, "lib/Thing.java", "class Thing {}\n")
    _commit(tmp_path)

    result = detect(tmp_path)

    assert result.languages == ["python", "java"]
    assert result.suggested_commands["tests"] == "pytest -q"


def test_vendored_and_hidden_directories_are_not_scanned(tmp_path):
    _touch(tmp_path, "node_modules/dep/index.js")
    _touch(tmp_path, ".venv/lib/site.py")
    _touch(tmp_path, ".ccpr/tool.py")
    _touch(tmp_path, ".git-like/a.py")

    result = detect(tmp_path)

    assert result.languages == []
    assert result.is_greenfield is True


def test_tracked_vendored_files_are_skipped_in_a_repo_too(tmp_path):
    _init_repo(tmp_path)
    _touch(tmp_path, "node_modules/dep/index.js")
    _commit(tmp_path)

    assert detect(tmp_path).languages == []


def test_the_extension_scan_looks_at_a_bounded_number_of_files(tmp_path, monkeypatch):
    from ccpr.setup import detect as detect_module

    monkeypatch.setattr(detect_module, "MAX_FILES_SCANNED", 3)
    for index in range(3):
        _touch(tmp_path, f"a{index}.txt")
    _touch(tmp_path, "z_late.py")

    assert detect(tmp_path).languages == []


def test_the_shallow_walk_does_not_descend_beyond_the_depth_limit(tmp_path):
    _touch(tmp_path, "a/b/c/d/e/deep.py")

    assert detect(tmp_path).languages == []


def test_pytest_is_suggested_only_when_it_is_evidenced(tmp_path):
    cases = {
        "pytest.ini": "[pytest]\n",
        "requirements.txt": "requests\npytest>=8\n",
        "setup.cfg": "[tool:pytest]\naddopts = -q\n",
        "pyproject.toml": "[project]\ndependencies = []\n[project.optional-dependencies]\ndev = ['pytest']\n",
        "requirements-dev.txt": "pytest\n",
        "requirements_test.txt": "pytest-cov\n",
        "noxfile.py": "def tests(session):\n    session.run('pytest')\n",
        "conftest.py": "",
        "tests/conftest.py": "import pytest\n",
    }
    for name, text in cases.items():
        root = tmp_path / name.replace(".", "_").replace("/", "_")
        _touch(root, name, text)
        _touch(root, "main.py")
        assert detect(root).suggested_commands["tests"] == "pytest -q", name

    plain = tmp_path / "plain"
    _touch(plain, "requirements.txt", "requests\n")
    _touch(plain, "main.py")
    assert detect(plain).suggested_commands["tests"] == "python3 -m unittest"


def test_a_noxfile_without_pytest_is_no_evidence_for_pytest(tmp_path):
    _touch(tmp_path, "noxfile.py", "def lint(session):\n    session.run('ruff', 'check')\n")
    _touch(tmp_path, "main.py")

    assert detect(tmp_path).suggested_commands["tests"] == "python3 -m unittest"


def test_pytest_evidence_is_only_read_from_the_first_64_kb_of_a_file(tmp_path):
    _touch(tmp_path, "requirements.txt", "requests\n" * 10000 + "pytest\n")
    _touch(tmp_path, "main.py")

    assert detect(tmp_path).suggested_commands["tests"] == "python3 -m unittest"


def test_a_directory_named_like_a_requirements_file_is_no_evidence_for_pytest(tmp_path):
    (tmp_path / "requirements-x.txt").mkdir()
    (tmp_path / "requirements-x.txt" / "pytest").write_text("pytest\n", encoding="utf-8")
    _touch(tmp_path, "main.py")

    assert detect(tmp_path).suggested_commands["tests"] == "python3 -m unittest"


def test_config_issues_are_the_formatted_issues_of_load_config(tmp_path, monkeypatch):
    from ccpr import resolver
    from ccpr.schema.document import Issue
    from ccpr.setup import detect as detect_module

    issues = (Issue("p/ccpr.config.yml", "version", "must be 1"), Issue("p/ccpr.config.yml", "x", "unknown"))
    monkeypatch.setattr(detect_module, "load_config", lambda root: resolver.ConfigLoad(None, None, issues))

    assert detect_module.config_issues(tmp_path) == [issue.format() for issue in issues]


def test_config_issues_is_empty_for_a_config_without_issues(tmp_path):
    from ccpr.setup.detect import config_issues

    assert config_issues(tmp_path) == []
    (tmp_path / "ccpr.config.yml").write_text("version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n")
    assert config_issues(tmp_path) == []


def test_config_issues_of_a_schema_invalid_config_file(tmp_path):
    from ccpr.setup.detect import config_issues

    (tmp_path / "ccpr.config.yml").write_text("version: 99\n", encoding="utf-8")

    assert config_issues(tmp_path)
    assert all(str(tmp_path / "ccpr.config.yml") in issue for issue in config_issues(tmp_path))


def test_detection_result_dict_has_no_config_issues_key(tmp_path):
    _init_repo(tmp_path)

    assert "config_issues" not in dataclasses.asdict(detect(tmp_path))


# ------------------------------------------- runnable suggested commands


def _python_project(root):
    _init_repo(root)
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    _commit(root)
    return root


def _local_tool(root, directory, name, mode=0o755):
    path = root / directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(mode)
    return path


def test_a_tool_in_the_project_venv_is_suggested_by_its_relative_path(tmp_path, fake_tools):
    _python_project(tmp_path)
    os.remove(fake_tools.directory / "pytest")
    _local_tool(tmp_path, ".venv/bin", "pytest")

    result = detect(tmp_path)

    assert result.suggested_commands["tests"] == ".venv/bin/pytest -q"
    assert result.suggested_commands["lint"] == "ruff check ."
    assert result.command_gaps == {}


def test_a_local_tool_wins_over_the_same_tool_on_path(tmp_path):
    _python_project(tmp_path)
    _local_tool(tmp_path, ".venv/bin", "pytest")

    assert detect(tmp_path).suggested_commands["tests"] == ".venv/bin/pytest -q"


@pytest.mark.parametrize(
    ("directory", "language_file", "language_text", "name", "command_name", "expected"),
    [
        ("node_modules/.bin", "package.json", "{}", "npm", "tests", "node_modules/.bin/npm test"),
        ("vendor/bin", "go.mod", "module x\n", "go", "lint", "vendor/bin/go vet ./..."),
        ("venv/bin", "pyproject.toml", "[tool.pytest]\n", "ruff", "lint", "venv/bin/ruff check ."),
    ],
)
def test_every_local_tool_directory_is_searched_whatever_the_language(
    tmp_path, directory, language_file, language_text, name, command_name, expected
):
    _init_repo(tmp_path)
    (tmp_path / language_file).write_text(language_text, encoding="utf-8")
    _commit(tmp_path)
    _local_tool(tmp_path, directory, name)

    assert detect(tmp_path).suggested_commands[command_name] == expected


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (".venv/bin", "venv/bin"),
        ("venv/bin", "node_modules/.bin"),
        ("node_modules/.bin", "vendor/bin"),
    ],
)
def test_the_first_local_tool_directory_in_the_documented_order_wins(tmp_path, fake_tools, first, second):
    _python_project(tmp_path)
    os.remove(fake_tools.directory / "pytest")
    _local_tool(tmp_path, second, "pytest")
    _local_tool(tmp_path, first, "pytest")

    assert detect(tmp_path).suggested_commands["tests"] == f"{first}/pytest -q"


def test_a_tool_found_only_on_path_is_suggested_unchanged_without_a_gap(tmp_path):
    _python_project(tmp_path)

    result = detect(tmp_path)

    assert result.suggested_commands["tests"] == "pytest -q"
    assert result.command_gaps == {}


def test_a_tool_found_nowhere_is_not_suggested_and_is_named_as_a_gap(tmp_path, fake_tools):
    _python_project(tmp_path)
    os.remove(fake_tools.directory / "pytest")

    result = detect(tmp_path)

    assert "tests" not in result.suggested_commands
    assert result.command_gaps == {
        "tests": {
            "command": "pytest -q",
            "reason": "pytest not found in .venv/bin, venv/bin, node_modules/.bin, vendor/bin or on PATH",
        }
    }
    assert result.suggested_commands["lint"] == "ruff check ."


def test_a_local_tool_without_the_execute_bit_is_a_gap(tmp_path, fake_tools):
    _python_project(tmp_path)
    os.remove(fake_tools.directory / "pytest")
    _local_tool(tmp_path, ".venv/bin", "pytest", mode=0o644)

    result = detect(tmp_path)

    assert "tests" not in result.suggested_commands
    assert result.command_gaps["tests"]["command"] == "pytest -q"


def test_an_empty_path_gives_gaps_and_does_not_raise(tmp_path, monkeypatch):
    _python_project(tmp_path)
    monkeypatch.setenv("PATH", "")

    result = detect(tmp_path)

    assert result.suggested_commands == {}
    assert set(result.command_gaps) == {"tests", "lint"}


def test_a_command_gap_is_json_serialisable(tmp_path, fake_tools):
    _python_project(tmp_path)
    os.remove(fake_tools.directory / "ruff")

    payload = json.loads(json.dumps(dataclasses.asdict(detect(tmp_path))))

    assert payload["command_gaps"]["lint"]["command"] == "ruff check ."


def test_a_slash_path_to_an_executable_file_is_kept_unchanged(tmp_path):
    _local_tool(tmp_path, "scripts", "check.sh")

    assert _resolve_suggestion(tmp_path, "scripts/check.sh --all") == ("scripts/check.sh --all", None)


def test_a_slash_path_to_a_missing_file_is_a_gap_without_a_path_search(tmp_path):
    command, reason = _resolve_suggestion(tmp_path, "scripts/check.sh --all")

    assert command is None
    assert reason == "scripts/check.sh is not an executable file"


def test_a_slash_path_to_a_file_without_the_execute_bit_is_a_gap(tmp_path):
    _local_tool(tmp_path, "scripts", "check.sh", mode=0o644)

    assert _resolve_suggestion(tmp_path, "scripts/check.sh")[0] is None


def test_a_shell_wrapper_is_runnable_and_its_inner_command_is_not_checked(tmp_path, fake_tools):
    fake_tools.install("sh")
    command = 'sh -c "nonexistent-tool --flag"'

    assert _resolve_suggestion(tmp_path, command) == (command, None)


def test_an_unparsable_command_is_a_gap(tmp_path):
    assert _resolve_suggestion(tmp_path, 'pytest "-q') == (None, "could not be parsed")


def test_an_empty_command_is_a_gap(tmp_path):
    assert _resolve_suggestion(tmp_path, "  ") == (None, "could not be parsed")
