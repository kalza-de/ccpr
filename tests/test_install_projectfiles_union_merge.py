"""`ensure_union_merge_attribute` reads `.gitattributes` as git does and appends in the file's own line ending."""

import subprocess

import pytest

from ccpr.install.projectfiles import UNION_MERGE_LINE, ensure_union_merge_attribute

LINE = UNION_MERGE_LINE


@pytest.mark.parametrize(
    "before, after",
    [
        pytest.param(b"* text=auto\r\n", b"* text=auto\r\n" + LINE.encode() + b"\r\n", id="crlf-file"),
        pytest.param(b"* text=auto", b"* text=auto\n" + LINE.encode() + b"\n", id="lf-no-final-newline"),
        pytest.param(
            b"* text=auto\r\nb", b"* text=auto\r\nb\r\n" + LINE.encode() + b"\r\n", id="crlf-no-final-newline"
        ),
        pytest.param(b"", LINE.encode() + b"\n", id="empty-file"),
        pytest.param(b"*.png binary\r", b"*.png binary\r\n" + LINE.encode() + b"\n", id="lone-cr-only-file"),
        pytest.param(
            b"\xc2\xa0" + LINE.encode(), b"\xc2\xa0" + LINE.encode() + b"\n" + LINE.encode() + b"\n", id="leading-nbsp"
        ),
        pytest.param(
            b"\x0c" + LINE.encode() + b"\n",
            b"\x0c" + LINE.encode() + b"\n" + LINE.encode() + b"\n",
            id="leading-formfeed",
        ),
        pytest.param(
            b"\x0b" + LINE.encode() + b"\n",
            b"\x0b" + LINE.encode() + b"\n" + LINE.encode() + b"\n",
            id="leading-vertical-tab",
        ),
        pytest.param(
            LINE.encode() + b"\xc2\xa0\n", LINE.encode() + b"\xc2\xa0\n" + LINE.encode() + b"\n", id="trailing-nbsp"
        ),
        pytest.param(
            b"foo\xe2\x80\xa8" + LINE.encode() + b"\n",
            b"foo\xe2\x80\xa8" + LINE.encode() + b"\n" + LINE.encode() + b"\n",
            id="line-separator-char",
        ),
    ],
)
def test_a_missing_line_is_appended_with_the_files_own_ending(tmp_path, before, after):
    (tmp_path / ".gitattributes").write_bytes(before)

    written = ensure_union_merge_attribute(tmp_path)

    assert written is True
    assert (tmp_path / ".gitattributes").read_bytes() == after


def test_a_missing_file_gets_just_the_line(tmp_path):
    assert ensure_union_merge_attribute(tmp_path) is True
    assert (tmp_path / ".gitattributes").read_bytes() == LINE.encode() + b"\n"


@pytest.mark.parametrize(
    "present",
    [
        pytest.param(LINE.encode() + b"\r\n", id="crlf"),
        pytest.param(b"  " + LINE.encode() + b" \t\n", id="spaces-and-tabs"),
        pytest.param(b"\t" + LINE.encode() + b"\t\r\n", id="tabs-crlf"),
        pytest.param(b"* text=auto\n" + LINE.encode() + b"\r", id="trailing-lone-cr-at-end-of-file"),
    ],
)
def test_a_line_git_reads_as_the_union_line_is_left_alone(tmp_path, present):
    (tmp_path / ".gitattributes").write_bytes(present)

    written = ensure_union_merge_attribute(tmp_path)

    assert written is False
    assert (tmp_path / ".gitattributes").read_bytes() == present


def test_git_applies_the_attribute_appended_after_a_line_it_does_not_read_as_ours(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitattributes").write_bytes(b"\xc2\xa0" + LINE.encode() + b"\n")

    ensure_union_merge_attribute(tmp_path)

    out = subprocess.run(
        ["git", "-C", str(tmp_path), "check-attr", "merge", "--", ".claude/agent-memory/x/MEMORY.md"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out.strip().endswith(": merge: union")


def test_git_applies_the_attribute_appended_to_a_file_ending_in_a_lone_cr(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitattributes").write_bytes(b"*.png binary\r")

    ensure_union_merge_attribute(tmp_path)

    out = subprocess.run(
        ["git", "-C", str(tmp_path), "check-attr", "merge", "--", ".claude/agent-memory/x/MEMORY.md"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out.strip().endswith(": merge: union")
