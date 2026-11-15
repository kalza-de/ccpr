"""`settings.add_allow_rules`: read-only allow rules in the user-local
`.claude/settings.local.json`, merged into what is there.
"""

import json
import os

import pytest

from ccpr.install import settings

RULE = "Read(//somewhere/ccpr/data/**)"
OTHER_RULE = "Read(//via/link/data/**)"


def _local(project):
    return project / ".claude" / "settings.local.json"


def _read(project):
    return json.loads(_local(project).read_text(encoding="utf-8"))


def test_the_file_is_created_with_the_rules_when_it_is_missing(tmp_path):
    added = settings.add_allow_rules(tmp_path, [RULE, OTHER_RULE])

    assert added == [RULE, OTHER_RULE]
    assert _read(tmp_path) == {"permissions": {"allow": [RULE, OTHER_RULE]}}


def test_every_other_key_and_entry_is_kept_and_the_rule_is_appended(tmp_path):
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).write_text(
        json.dumps(
            {
                "env": {"A": "1"},
                "permissions": {
                    "defaultMode": "auto",
                    "allow": ["Bash(ls:*)"],
                    "additionalDirectories": ["/other/dir"],
                },
            }
        ),
        encoding="utf-8",
    )

    added = settings.add_allow_rules(tmp_path, [RULE])

    assert added == [RULE]
    assert _read(tmp_path) == {
        "env": {"A": "1"},
        "permissions": {
            "defaultMode": "auto",
            "allow": ["Bash(ls:*)", RULE],
            "additionalDirectories": ["/other/dir"],
        },
    }


def test_rules_that_are_already_listed_are_not_added_again_and_the_file_is_not_rewritten(tmp_path):
    settings.add_allow_rules(tmp_path, [RULE])
    before = _local(tmp_path).read_bytes()
    mtime = _local(tmp_path).stat().st_mtime_ns

    added = settings.add_allow_rules(tmp_path, [RULE])

    assert added == []
    assert _local(tmp_path).read_bytes() == before
    assert _local(tmp_path).stat().st_mtime_ns == mtime


def test_only_the_missing_rules_are_added_and_reported(tmp_path):
    settings.add_allow_rules(tmp_path, [RULE])

    added = settings.add_allow_rules(tmp_path, [RULE, OTHER_RULE])

    assert added == [OTHER_RULE]
    assert _read(tmp_path)["permissions"]["allow"] == [RULE, OTHER_RULE]


def test_no_rules_given_creates_no_file(tmp_path):
    assert settings.add_allow_rules(tmp_path, []) == []
    assert not _local(tmp_path).exists()


def test_a_permissions_object_without_the_list_gets_it(tmp_path):
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).write_text('{"permissions": {"defaultMode": "auto"}}', encoding="utf-8")

    settings.add_allow_rules(tmp_path, [RULE])

    assert _read(tmp_path)["permissions"] == {"defaultMode": "auto", "allow": [RULE]}


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{not json", "invalid JSON"),
        ("[]", "expected a JSON object at the top level"),
        ('{"permissions": []}', "permissions: expected a JSON object"),
        ('{"permissions": {"allow": "x"}}', "permissions.allow: expected a JSON array"),
        (b"\xff\xfe", "cannot read file"),
    ],
)
def test_a_file_that_cannot_be_merged_is_refused_naming_it_and_left_as_it_was(tmp_path, content, reason):
    _local(tmp_path).parent.mkdir()
    raw = content if isinstance(content, bytes) else content.encode()
    _local(tmp_path).write_bytes(raw)

    with pytest.raises(settings.InvalidSettingsError, match=reason) as caught:
        settings.add_allow_rules(tmp_path, [RULE])

    assert str(_local(tmp_path)) in str(caught.value)
    assert _local(tmp_path).read_bytes() == raw


def test_a_symlinked_file_is_refused_and_its_target_left_alone(tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).symlink_to(target)

    with pytest.raises(settings.InvalidSettingsError, match="symlink"):
        settings.add_allow_rules(tmp_path, [RULE])

    assert target.read_text(encoding="utf-8") == "{}"


def test_a_file_that_cannot_be_opened_is_refused_naming_it(tmp_path):
    _local(tmp_path).parent.mkdir()
    _local(tmp_path).write_text("{}", encoding="utf-8")
    os.chmod(_local(tmp_path), 0)
    try:
        if os.access(_local(tmp_path), os.R_OK):
            pytest.skip("this user can read a mode 000 file")
        with pytest.raises(settings.InvalidSettingsError, match="cannot read file") as caught:
            settings.add_allow_rules(tmp_path, [RULE])
    finally:
        os.chmod(_local(tmp_path), 0o600)

    assert str(_local(tmp_path)) in str(caught.value)
