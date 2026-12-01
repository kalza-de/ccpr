"""`settings.set_auto_compact_window`: `autoCompactWindow` in the user-local
`.claude/settings.local.json`, set only when the key is missing.
"""

import json

import pytest

from ccpr.install import settings

VALUE = 123456


def _local(project):
    return project / ".claude" / "settings.local.json"


def _read(project):
    return json.loads(_local(project).read_text(encoding="utf-8"))


def test_sets_the_key_in_a_missing_file(tmp_path):
    written = settings.set_auto_compact_window(tmp_path, VALUE)

    assert written is True
    assert _read(tmp_path) == {"autoCompactWindow": VALUE}


def test_keeps_every_other_entry(tmp_path):
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).write_text(
        json.dumps({"env": {"A": "1"}, "permissions": {"allow": ["Bash(ls:*)"]}}), encoding="utf-8"
    )

    written = settings.set_auto_compact_window(tmp_path, VALUE)

    assert written is True
    assert _read(tmp_path) == {"env": {"A": "1"}, "permissions": {"allow": ["Bash(ls:*)"]}, "autoCompactWindow": VALUE}


@pytest.mark.parametrize("existing", [200000, "big", None, [1]])
def test_keeps_a_different_existing_value_and_writes_nothing(tmp_path, existing):
    _local(tmp_path).parent.mkdir()
    raw = json.dumps({"autoCompactWindow": existing}).encode()
    _local(tmp_path).write_bytes(raw)

    written = settings.set_auto_compact_window(tmp_path, VALUE)

    assert written is False
    assert _local(tmp_path).read_bytes() == raw


def test_second_call_returns_false_and_leaves_the_bytes(tmp_path):
    settings.set_auto_compact_window(tmp_path, VALUE)
    before = _local(tmp_path).read_bytes()
    mtime = _local(tmp_path).stat().st_mtime_ns

    assert settings.set_auto_compact_window(tmp_path, VALUE) is False
    assert _local(tmp_path).read_bytes() == before
    assert _local(tmp_path).stat().st_mtime_ns == mtime


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{not json", "invalid JSON"),
        ("[]", "expected a JSON object at the top level"),
        (b"\xff\xfe", "cannot read file"),
    ],
)
def test_a_file_that_cannot_be_read_is_refused_and_left_as_it_was(tmp_path, content, reason):
    _local(tmp_path).parent.mkdir()
    raw = content if isinstance(content, bytes) else content.encode()
    _local(tmp_path).write_bytes(raw)

    with pytest.raises(settings.InvalidSettingsError, match=reason):
        settings.set_auto_compact_window(tmp_path, VALUE)

    assert _local(tmp_path).read_bytes() == raw


def test_a_symlinked_file_is_refused_and_its_target_left_alone(tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).symlink_to(target)

    with pytest.raises(settings.InvalidSettingsError, match="symlink"):
        settings.set_auto_compact_window(tmp_path, VALUE)

    assert target.read_text(encoding="utf-8") == "{}"
