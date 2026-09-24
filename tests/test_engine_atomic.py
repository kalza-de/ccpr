"""Tests for the atomic file-write helper: write to a sibling `.tmp`
file, fsync it, then `os.replace` so a crash mid-write never leaves a
corrupt or half-written file at the real path.
"""

import os

import pytest

from ccpr.engine import atomic


def test_write_text_creates_the_file_with_the_given_content(tmp_path):
    target = tmp_path / "run.md"

    atomic.write_text(target, "hello\n")

    assert target.read_text(encoding="utf-8") == "hello\n"


def test_write_text_leaves_no_tmp_file_behind(tmp_path):
    target = tmp_path / "run.md"

    atomic.write_text(target, "hello\n")

    assert not (tmp_path / "run.md.tmp").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["run.md"]


def test_write_text_overwrites_existing_content(tmp_path):
    target = tmp_path / "run.md"
    target.write_text("old\n", encoding="utf-8")

    atomic.write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "new\n"


def test_failing_write_does_not_destroy_the_previous_file(tmp_path, monkeypatch):
    target = tmp_path / "run.md"
    target.write_text("previous\n", encoding="utf-8")

    def _boom(*args, **kwargs):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(os, "fsync", _boom)

    with pytest.raises(OSError):
        atomic.write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "previous\n"
    assert not (tmp_path / "run.md.tmp").exists()
