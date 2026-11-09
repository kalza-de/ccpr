"""Tests for `gitops.run_nul` against a fake `subprocess.run`, so the byte
handling is pinned on every platform (not only where a non-UTF-8 file name
can be created)."""

import subprocess

import pytest

from ccpr.engine import gitops


def _fake_git(monkeypatch, *, returncode=0, stdout=b"", stderr=b""):
    calls = []

    def _fake_run(args, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(args, returncode=returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(subprocess, "run", _fake_run)
    return calls


def test_run_nul_decodes_names_with_surrogateescape_keeps_cr_and_drops_empty_fields(monkeypatch, tmp_path):
    _fake_git(monkeypatch, stdout=b"a\xffb\0c\r\0\0")

    assert gitops.run_nul(tmp_path, ["ls-files", "-z"]) == ["a\udcffb", "c\r"]


def test_run_nul_writes_names_to_stdin_as_nul_terminated_bytes_without_text_mode(monkeypatch, tmp_path):
    calls = _fake_git(monkeypatch)

    gitops.run_nul(tmp_path, ["add"], names=["q\udcffz", "r\r"])

    assert calls[0]["input"] == b"q\xffz\x00r\r\x00"
    assert not calls[0].get("text")
    assert not calls[0].get("universal_newlines")


def test_run_nul_error_message_holds_only_the_first_stderr_line(monkeypatch, tmp_path):
    _fake_git(monkeypatch, returncode=128, stderr=b"fatal: boom\nsecond line")

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.run_nul(tmp_path, ["status"])

    assert "fatal: boom" in str(excinfo.value)
    assert "second line" not in str(excinfo.value)


def test_run_nul_passes_the_timeout_to_the_process(monkeypatch, tmp_path):
    calls = _fake_git(monkeypatch)

    gitops.run_nul(tmp_path, ["ls-files", "-z"], timeout=7)

    assert calls[0]["timeout"] == 7


def test_run_nul_passes_no_timeout_by_default(monkeypatch, tmp_path):
    calls = _fake_git(monkeypatch)

    gitops.run_nul(tmp_path, ["ls-files", "-z"])

    assert calls[0]["timeout"] is None
