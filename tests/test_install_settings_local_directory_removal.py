"""`settings.remove_additional_directories`: entries of `permissions.additionalDirectories` in the user-local
`.claude/settings.local.json` taken out, everything else left as it is.
"""

import json
import os

import pytest

from ccpr.install import settings

DIRECTORY = "/somewhere/project.worktrees"


def _local(project):
    return project / ".claude" / "settings.local.json"


def _write(project, data):
    _local(project).parent.mkdir(exist_ok=True)
    _local(project).write_text(json.dumps(data), encoding="utf-8")


def _read(project):
    return json.loads(_local(project).read_text(encoding="utf-8"))


def test_a_missing_file_is_not_created(tmp_path):
    removed = settings.remove_additional_directories(tmp_path, [DIRECTORY])

    assert removed == []
    assert not _local(tmp_path).exists()


def test_the_listed_entry_is_removed_and_every_other_key_and_entry_is_kept(tmp_path):
    _write(
        tmp_path,
        {
            "env": {"A": "1"},
            "permissions": {
                "defaultMode": "auto",
                "allow": ["Bash(ls:*)"],
                "additionalDirectories": ["/other/dir", DIRECTORY, 7],
            },
        },
    )

    removed = settings.remove_additional_directories(tmp_path, [DIRECTORY])

    assert removed == [DIRECTORY]
    assert _read(tmp_path) == {
        "env": {"A": "1"},
        "permissions": {"defaultMode": "auto", "allow": ["Bash(ls:*)"], "additionalDirectories": ["/other/dir", 7]},
    }


def test_each_of_several_spellings_is_removed_and_only_those_are_reported(tmp_path):
    _write(tmp_path, {"permissions": {"additionalDirectories": [DIRECTORY, "/real/project.worktrees", "/keep"]}})

    removed = settings.remove_additional_directories(tmp_path, [DIRECTORY, "/real/project.worktrees", "/absent"])

    assert removed == [DIRECTORY, "/real/project.worktrees"]
    assert _read(tmp_path)["permissions"]["additionalDirectories"] == ["/keep"]


@pytest.mark.parametrize(
    "data",
    [{}, {"permissions": {}}, {"permissions": {"additionalDirectories": ["/other"]}}],
    ids=["empty", "no-list", "other-entry-only"],
)
def test_a_file_without_the_entry_is_not_rewritten(tmp_path, data):
    _write(tmp_path, data)
    before = _local(tmp_path).read_bytes()
    mtime = _local(tmp_path).stat().st_mtime_ns

    removed = settings.remove_additional_directories(tmp_path, [DIRECTORY])

    assert removed == []
    assert _local(tmp_path).read_bytes() == before
    assert _local(tmp_path).stat().st_mtime_ns == mtime


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{not json", "invalid JSON"),
        ("[]", "expected a JSON object at the top level"),
        ('{"permissions": []}', "permissions: expected a JSON object"),
        ('{"permissions": {"additionalDirectories": "x"}}', "permissions.additionalDirectories: expected a JSON array"),
        (b"\xff\xfe", "cannot read file"),
    ],
)
def test_a_file_that_cannot_be_read_is_refused_naming_it_and_left_as_it_was(tmp_path, content, reason):
    _local(tmp_path).parent.mkdir()
    raw = content if isinstance(content, bytes) else content.encode()
    _local(tmp_path).write_bytes(raw)

    with pytest.raises(settings.InvalidSettingsError, match=reason) as caught:
        settings.remove_additional_directories(tmp_path, [DIRECTORY])

    assert str(_local(tmp_path)) in str(caught.value)
    assert _local(tmp_path).read_bytes() == raw


def test_a_symlinked_file_is_refused_and_its_target_left_alone(tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).symlink_to(target)

    with pytest.raises(settings.InvalidSettingsError, match="symlink"):
        settings.remove_additional_directories(tmp_path, [DIRECTORY])

    assert target.read_text(encoding="utf-8") == "{}"


def test_a_file_that_cannot_be_opened_is_refused_naming_it(tmp_path):
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).write_text("{}", encoding="utf-8")
    os.chmod(_local(tmp_path), 0)
    try:
        if os.access(_local(tmp_path), os.R_OK):
            pytest.skip("this user can read a mode 000 file")
        with pytest.raises(settings.InvalidSettingsError, match="cannot read file") as caught:
            settings.remove_additional_directories(tmp_path, [DIRECTORY])
    finally:
        os.chmod(_local(tmp_path), 0o600)

    assert str(_local(tmp_path)) in str(caught.value)
