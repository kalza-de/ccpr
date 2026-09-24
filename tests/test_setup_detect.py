"""Tests for `ccpr.setup.detect` (IC-29): deterministic, local,
network-free project detection backing `ccpr config detect` and the
`project-setup` playbook's `detect` step.
"""

import dataclasses
import json
import subprocess

from ccpr.setup.detect import detect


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
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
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
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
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
