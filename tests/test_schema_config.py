"""Tests for the ccpr.config.yml project config schema."""

import pytest

from ccpr.schema.config import ProjectConfig, SetupAnswers
from ccpr.schema.loader import load_dataclass

VALID_FILES = {
    "version": 1,
    "work_items": {"provider": "files"},
    "companion_level": "phase",
}


def test_valid_files_provider_config_loads_without_issues():
    instance, issues = load_dataclass(VALID_FILES, ProjectConfig)

    assert issues == []
    assert instance.work_items.provider == "files"


def test_youtrack_provider_without_youtrack_block_is_rejected():
    data = {
        "version": 1,
        "work_items": {"provider": "youtrack"},
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any("youtrack" in i.reason.lower() for i in issues)


def test_youtrack_provider_with_instance_and_project_only_passes():
    # Since IC-45, ccpr.config.yml never carries a token source itself
    # -- instance + project is a complete, valid youtrack block.
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "DEMO"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []


def test_youtrack_provider_with_token_env_in_repo_config_is_rejected_hard():
    # IC-45: a token source no longer belongs in the versioned
    # ccpr.config.yml at all -- no compatibility shim, rejected with a
    # message pointing at `ccpr config` instead of the old
    # "exactly one of token_env/token_file" cross-field rule.
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "instance": "tracker-1",
                "project": "DEMO",
                "token_env": "YOUTRACK_TOKEN",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    issue = next(i for i in issues if i.field_path == "work_items.youtrack.token_env")
    assert "ccpr config" in issue.reason


def test_youtrack_provider_with_token_file_in_repo_config_is_rejected_hard():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "instance": "tracker-1",
                "project": "DEMO",
                "token_file": "/run/secrets/youtrack",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    issue = next(i for i in issues if i.field_path == "work_items.youtrack.token_file")
    assert "ccpr config" in issue.reason


def test_youtrack_config_accepts_type_state_priority_maps_and_milestone_mode():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "instance": "tracker-1",
                "project": "DEMO",
                "type_map": {"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"},
                "state_map": {"open": "Open", "in-progress": "In Progress", "done": "Fixed", "wont-do": "Won't fix"},
                "priority_map": {"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"},
                "milestone_mode": "human",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    youtrack = instance.work_items.youtrack
    assert youtrack.type_map == {"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"}
    assert youtrack.state_map["done"] == "Fixed"
    assert youtrack.priority_map["low"] == "Low"
    assert youtrack.milestone_mode == "human"


def test_youtrack_config_accepts_a_list_valued_map_entry():
    # Manual-check finding F3 (MEDIUM, PO decision: option a): YouTrack's
    # default Priority bundle has 5 values (Show-stopper, Critical,
    # Major, Normal, Minor) vs ccpr's 4 -- a ccpr key may map to a
    # non-empty list of tracker values instead of a single string, so
    # both "Critical" and "Show-stopper" can read back as ccpr's
    # "critical" without either being silently dropped.
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "instance": "tracker-1",
                "project": "DEMO",
                "priority_map": {
                    "critical": ["Critical", "Show-stopper"],
                    "high": "Major",
                    "medium": "Normal",
                    "low": "Minor",
                },
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    assert instance.work_items.youtrack.priority_map["critical"] == ["Critical", "Show-stopper"]


def test_youtrack_config_maps_and_milestone_mode_default_when_omitted():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "DEMO"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    youtrack = instance.work_items.youtrack
    assert youtrack.type_map is None
    assert youtrack.state_map is None
    assert youtrack.priority_map is None
    assert youtrack.milestone_mode == "engine"


def test_youtrack_config_rejects_an_unknown_milestone_mode():
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "DEMO", "milestone_mode": "auto"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    issue = next(i for i in issues if i.field_path == "work_items.youtrack.milestone_mode")
    assert "auto" in issue.reason


def test_youtrack_project_rejects_a_path_traversal_shape():
    # Pentest HIGH-001: `project` is interpolated into admin API URLs
    # unencoded elsewhere in the provider -- a value like this would
    # let a tampered ccpr.config.yml reach an arbitrary admin endpoint
    # with the youtrack token attached. Rejected at the schema level so
    # `ccpr check` catches it before the provider ever sends a request.
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "PROJ/../../../admin/users"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any("PROJ/../../../admin/users" in i.reason for i in issues)


def test_youtrack_project_rejects_a_trailing_newline_shape():
    # Pentest LOW-003: Python's `$` matches just before a single
    # trailing newline at the end of the string, so a naive `^...$`
    # shape check lets "PROJ\n" through even though it isn't the exact
    # shape the error message claims to enforce.
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "PROJ\n"},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any("PROJ" in i.reason and "must match" in i.reason for i in issues)


@pytest.mark.parametrize("project", ["DEMO", "0-6", "My_Project-1"])
def test_youtrack_project_accepts_typical_shapes(project):
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": project},
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []


def test_youtrack_base_url_must_be_https():
    instance, issues = load_dataclass(_youtrack_data("http://example.invalid"), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_youtrack_base_url_allows_plain_http_for_loopback_hosts(host):
    instance, issues = load_dataclass(_youtrack_data(f"http://{host}:8080"), SetupAnswers)

    assert issues == []


# ---------------------------------------------------- IC-56 private-IP http


def _youtrack_data(base_url):
    """`ccpr config write` answers whose credentials entry carries `base_url`:
    the one place a tracker host is still written, so where its shape is checked.
    """
    return {
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "DEMO"},
        },
        "companion_level": "phase",
        "youtrack_credentials": {"token_env": "YOUTRACK_TOKEN", "base_url": base_url},
    }


@pytest.mark.parametrize(
    "base_url",
    [
        "http://10.0.0.5:8080",
        "http://10.255.255.255",
        "http://172.16.0.1",
        "http://172.31.255.255",
        "http://192.168.0.1",
        "http://192.168.255.255",
        "http://[fd00::1]:8080",
        "http://[fdff:ffff::1]",
    ],
)
def test_youtrack_base_url_allows_plain_http_for_a_literal_private_ip_host(base_url):
    # IC-56: the schema check relaxes structurally for a literal
    # private-IP host -- whether a token is actually ever sent there
    # still depends on the user-local `allow_insecure_http` opt-in,
    # enforced separately at token-resolution time (ccpr.credentials).
    instance, issues = load_dataclass(_youtrack_data(base_url), SetupAnswers)

    assert issues == []


@pytest.mark.parametrize(
    "base_url",
    [
        "http://100.64.0.0",
        "http://100.64.0.1",
        "http://100.100.100.100",
        "http://100.127.255.255",
    ],
)
def test_youtrack_base_url_rejects_plain_http_for_cgnat_shared_address_space(base_url):
    # PO decision (post-review): 100.64.0.0/10 is ISP-shared CGNAT
    # space, not a single operator's own private network -- an
    # arbitrary other customer behind the same carrier-grade NAT could
    # share that address, so it's no longer treated as "private"
    # enough for the plain-http exception.
    instance, issues = load_dataclass(_youtrack_data(base_url), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


@pytest.mark.parametrize(
    "base_url",
    [
        "http://172.15.255.255",  # just below 172.16.0.0/12
        "http://172.32.0.0",  # just above 172.16.0.0/12
        "http://9.255.255.255",  # just below 10.0.0.0/8
        "http://11.0.0.0",  # just above 10.0.0.0/8
        "http://192.167.255.255",  # just below 192.168.0.0/16
        "http://192.169.0.0",  # just above 192.168.0.0/16
    ],
)
def test_youtrack_base_url_rejects_plain_http_just_outside_a_private_range(base_url):
    instance, issues = load_dataclass(_youtrack_data(base_url), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


def test_youtrack_base_url_rejects_plain_http_for_a_public_ip():
    instance, issues = load_dataclass(_youtrack_data("http://8.8.8.8"), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


@pytest.mark.parametrize(
    "base_url",
    [
        "http://[fcff:ffff::1]",  # just below fd00::/8
        "http://[fe00::1]",  # just above fd00::/8
        "http://[2001:db8::1]",  # an ordinary global unicast address
        "http://[::1a]",  # not loopback (that's exactly ::1), not private either
    ],
)
def test_youtrack_base_url_rejects_plain_http_for_a_non_private_ipv6_address(base_url):
    instance, issues = load_dataclass(_youtrack_data(base_url), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


def test_youtrack_base_url_rejects_plain_http_for_a_hostname_even_if_it_looks_like_an_ip():
    # No DNS resolution anywhere in this check -- a hostname that
    # merely embeds an IP-looking prefix must never be treated as the
    # literal IP itself.
    instance, issues = load_dataclass(_youtrack_data("http://10.0.0.5.evil.com"), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


def test_youtrack_base_url_rejects_plain_http_for_an_ordinary_hostname():
    instance, issues = load_dataclass(_youtrack_data("http://internal-tracker"), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


def test_youtrack_base_url_rejects_an_ipv4_mapped_ipv6_private_address():
    # ::ffff:10.0.0.5 technically maps to a private IPv4 address, but
    # is a known IP-filter-bypass trick -- fail closed rather than
    # unwrap it.
    instance, issues = load_dataclass(_youtrack_data("http://[::ffff:10.0.0.5]"), SetupAnswers)

    assert instance is None
    assert any("https" in i.reason.lower() for i in issues)


def test_youtrack_base_url_rejects_a_private_ip_host_with_userinfo():
    # http://user@10.0.0.5 is a classic host-confusion vector -- fail
    # closed even though `urlsplit` unambiguously resolves the host to
    # a private IP here.
    instance, issues = load_dataclass(_youtrack_data("http://x@10.0.0.5"), SetupAnswers)

    assert instance is None
    assert any("userinfo" in i.reason.lower() for i in issues)


def test_youtrack_base_url_rejects_a_malformed_ipv4_in_brackets():
    # http://[10.0.0.5] is malformed (brackets are IPv6-only per RFC
    # 3986) -- urlsplit() itself raises ValueError; the schema check
    # must turn that into a validation issue, not crash.
    instance, issues = load_dataclass(_youtrack_data("http://[10.0.0.5]"), SetupAnswers)

    assert instance is None
    assert any("is not a parsable url" in i.reason.lower() for i in issues)


def test_youtrack_base_url_rejects_a_loopback_host_with_userinfo():
    # L1 (security review): userinfo is a host-confusion vector on a
    # loopback host too, not only a private-IP one.
    instance, issues = load_dataclass(_youtrack_data("http://x@127.0.0.1"), SetupAnswers)

    assert instance is None
    assert any("userinfo" in i.reason.lower() for i in issues)


@pytest.mark.parametrize("base_url", ["http://10.0.0.5:abc", "http://10.0.0.5:99999"])
def test_youtrack_base_url_rejects_an_invalid_port(base_url):
    # Orchestrator probe: urlsplit().port raises ValueError lazily for
    # a non-numeric or out-of-range port -- accessing .hostname alone
    # (the old check) never triggers that validation.
    instance, issues = load_dataclass(_youtrack_data(base_url), SetupAnswers)

    assert instance is None
    assert any("has an invalid port" in i.reason.lower() for i in issues)


@pytest.mark.parametrize("base_url", ["http://[fd00::1%eth0]", "http://[fd00::1%25eth0]:8080"])
def test_youtrack_base_url_rejects_an_ipv6_zone_id(base_url):
    # Orchestrator probe: ipaddress.ip_address() accepts an IPv6 zone
    # id (a scope id like %eth0, raw or percent-encoded) and still
    # reports the address as being inside a private network -- must
    # not let an attacker-chosen interface name smuggle a host past
    # the private-IP check.
    instance, issues = load_dataclass(_youtrack_data(base_url), SetupAnswers)

    assert instance is None
    assert any("percent" in i.reason.lower() for i in issues)


def test_companion_level_rejects_unknown_value():
    data = {**VALID_FILES, "companion_level": "always"}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path == "companion_level" for i in issues)


def test_commands_mapping_allows_free_keys():
    data = {**VALID_FILES, "commands": {"tests": "pytest -q", "lint": "ruff check ."}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    assert instance.commands["tests"] == "pytest -q"


def test_recipe_sources_defaults_to_none():
    instance, issues = load_dataclass(VALID_FILES, ProjectConfig)

    assert issues == []
    assert instance.recipe_sources is None


def test_project_field_defaults_to_none_for_backward_compatibility():
    instance, issues = load_dataclass(VALID_FILES, ProjectConfig)

    assert issues == []
    assert instance.project is None


def test_project_meta_loads_with_type_and_git_host():
    data = {**VALID_FILES, "project": {"type": "service", "git_host": "github"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    assert instance.project.type == "service"
    assert instance.project.git_host == "github"


def test_project_meta_rejects_unknown_type():
    data = {**VALID_FILES, "project": {"type": "spaceship", "git_host": "github"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path == "project.type" for i in issues)


def test_project_meta_rejects_unknown_git_host():
    data = {**VALID_FILES, "project": {"type": "service", "git_host": "bitbucket"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path == "project.git_host" for i in issues)


def test_project_meta_accepts_unknown_as_a_valid_git_host():
    data = {**VALID_FILES, "project": {"type": "cli", "git_host": "unknown"}}

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []


# `ccpr config write --answers <file.yml>`'s SetupAnswers shape.


def test_setup_answers_minimal_answers_load():
    data = {"work_items": {"provider": "files"}, "companion_level": "phase"}

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.companion_level == "phase"


def test_setup_answers_raw_token_field_under_youtrack_is_rejected_not_written():
    data = {
        "work_items": {
            "provider": "youtrack",
            "youtrack": {
                "instance": "tracker-1",
                "project": "DEMO",
                "token": "secret-value-that-must-never-be-written",
            },
        },
        "companion_level": "phase",
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert instance is None
    assert any(i.field_path == "work_items.youtrack.token" and i.reason == "unknown field" for i in issues)


def test_setup_answers_project_type_and_git_host_are_optional_overrides():
    data = {
        "work_items": {"provider": "files"},
        "companion_level": "step",
        "project_type": "library",
        "git_host": "gitlab",
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.project_type == "library"
    assert instance.git_host == "gitlab"


def test_setup_answers_commands_and_regulatory_are_optional():
    data = {"work_items": {"provider": "files"}, "companion_level": "phase"}

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.commands is None
    assert instance.regulatory is None
    assert instance.recipe_sources is None
    assert instance.youtrack_credentials is None


def test_setup_answers_youtrack_credentials_with_token_env_loads():
    data = {
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "DEMO"},
        },
        "companion_level": "phase",
        "youtrack_credentials": {"token_env": "YOUTRACK_TOKEN", "base_url": "https://youtrack.example.com"},
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert issues == []
    assert instance.youtrack_credentials.token_env == "YOUTRACK_TOKEN"
    assert instance.youtrack_credentials.token_file is None


def test_setup_answers_youtrack_credentials_rejects_a_raw_token_field():
    data = {
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "youtrack_credentials": {"token": "super-secret-do-not-write-me"},
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert instance is None
    assert any(i.field_path == "youtrack_credentials.token" and i.reason == "unknown field" for i in issues)


def test_setup_answers_youtrack_credentials_rejects_both_sources_given():
    data = {
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "youtrack_credentials": {"token_env": "X", "token_file": "/tmp/y"},
    }

    instance, issues = load_dataclass(data, SetupAnswers)

    assert instance is None
    assert any("exactly one of" in i.reason for i in issues)


def test_playbook_config_keys_are_rejected_as_renamed_to_recipe():
    data = {
        "version": 1,
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "default_playbook": "bugfix",
        "playbook_sources": ["shared"],
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    reasons = {i.field_path: i.reason for i in issues}
    assert "removed" in reasons["default_playbook"]
    assert "renamed to 'recipe_sources'" in reasons["playbook_sources"]


@pytest.mark.parametrize("cls", [ProjectConfig, SetupAnswers])
def test_default_recipe_is_rejected_as_removed(cls):
    data = {
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "default_recipe": "bugfix",
    }
    if cls is ProjectConfig:
        data["version"] = 1

    instance, issues = load_dataclass(data, cls)

    assert instance is None
    reasons = {i.field_path: i.reason for i in issues}
    assert "removed" in reasons["default_recipe"]
    assert "ccpr runs start" in reasons["default_recipe"]


def test_youtrack_config_sprint_field_defaults_to_sprints_and_is_configurable():
    base = {"instance": "tracker-1", "project": "DEMO"}

    def load(youtrack):
        data = {
            "version": 1,
            "work_items": {"provider": "youtrack", "youtrack": youtrack},
            "companion_level": "phase",
        }
        return load_dataclass(data, ProjectConfig)

    default, issues = load(base)
    assert issues == []
    assert default.work_items.youtrack.sprint_field == "Sprints"

    custom, issues = load({**base, "sprint_field": "Iterations"})
    assert issues == []
    assert custom.work_items.youtrack.sprint_field == "Iterations"


def test_youtrack_config_milestone_field_defaults_to_fix_versions_and_is_configurable():
    base = {"instance": "tracker-1", "project": "DEMO"}

    def load(youtrack):
        data = {
            "version": 1,
            "work_items": {"provider": "youtrack", "youtrack": youtrack},
            "companion_level": "phase",
        }
        return load_dataclass(data, ProjectConfig)

    default, issues = load(base)
    assert issues == []
    assert default.work_items.youtrack.milestone_field == "Fix versions"

    custom, issues = load({**base, "milestone_field": "Releases"})
    assert issues == []
    assert custom.work_items.youtrack.milestone_field == "Releases"


def test_project_meta_accepts_an_optional_key():
    data = {
        "version": 1,
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "project": {"type": "cli", "git_host": "unknown", "key": "APP"},
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    assert instance.project.key == "APP"


@pytest.mark.parametrize("key", ["", "bad key", "a/b", "APP\n", "x;y", "Ä"])
def test_project_meta_rejects_a_key_outside_the_safe_shape(key):
    data = {
        "version": 1,
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "project": {"type": "cli", "git_host": "unknown", "key": key},
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path == "project" and "key" in i.reason for i in issues)


@pytest.mark.parametrize("key", ["APP", "my-app_2", "a"])
def test_project_meta_accepts_a_safe_key(key):
    data = {
        "version": 1,
        "work_items": {"provider": "files"},
        "companion_level": "phase",
        "project": {"type": "cli", "git_host": "unknown", "key": key},
    }

    instance, issues = load_dataclass(data, ProjectConfig)

    assert issues == []
    assert instance.project.key == key


@pytest.mark.parametrize("where", ["top", "work_items", "youtrack"])
def test_a_login_in_the_repo_config_is_rejected(where):
    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "DEMO"},
        },
        "companion_level": "phase",
    }
    target = {"top": data, "work_items": data["work_items"], "youtrack": data["work_items"]["youtrack"]}[where]
    target["login"] = "jdoe"

    instance, issues = load_dataclass(data, ProjectConfig)

    assert instance is None
    assert any(i.field_path.endswith("login") for i in issues)


@pytest.mark.parametrize(
    "base_url",
    [
        "https://legit.example:443@evil.example",
        "https://evil.example\\@legit.example",
        "https://legit.example?@evil.example",
        "https://legit.example#@evil.example",
        "https://legit.example/a b",
        "https://legit.example\n",
        "https://legit.example\x00",
        "https://legit.example%40evil.example",
        "https://evil.example%2flegit.example",
    ],
)
def test_youtrack_base_url_that_url_parsers_read_differently_is_rejected(base_url):
    instance, issues = load_dataclass(_youtrack_data(base_url), SetupAnswers)

    assert instance is None
    assert any("base_url" in i.reason for i in issues)


# ------------------------------------------------- symbolic instance (IC-154)


def _youtrack_config_data(**youtrack_fields):
    return {
        "version": 1,
        "work_items": {"provider": "youtrack", "youtrack": {"project": "DEMO", **youtrack_fields}},
        "companion_level": "phase",
    }


def _issue_text(issue):
    return f"{issue.field_path}: {issue.reason}"


def test_youtrack_with_a_valid_instance_only_passes():
    instance, issues = load_dataclass(_youtrack_config_data(instance="tracker-1"), ProjectConfig)

    assert issues == []
    assert instance.work_items.youtrack.instance == "tracker-1"


@pytest.mark.parametrize("with_instance", [False, True], ids=["base_url alone", "base_url next to instance"])
def test_youtrack_with_a_base_url_is_refused_with_the_way_out_and_without_echoing_the_host(with_instance):
    url = "https://youtrack.example.com"
    fields = {"base_url": url, **({"instance": "tracker-1"} if with_instance else {})}

    instance, issues = load_dataclass(_youtrack_config_data(**fields), ProjectConfig)

    assert instance is None
    text = " ".join(_issue_text(i) for i in issues if i.field_path.endswith("base_url"))
    assert "base_url" in text
    assert "instance" in text
    assert "ccpr config write" in text
    assert url not in " ".join(_issue_text(i) for i in issues)


def test_youtrack_with_neither_base_url_nor_instance_says_instance_is_required():
    instance, issues = load_dataclass(_youtrack_config_data(), ProjectConfig)

    assert instance is None
    assert any("instance" in _issue_text(i) and "required" in _issue_text(i) for i in issues)


@pytest.mark.parametrize("name", ["", "has space", "https://example.invalid", "a/b", "x\n", "name:1"])
def test_youtrack_instance_rejects_a_name_that_could_be_an_address(name):
    instance, issues = load_dataclass(_youtrack_config_data(instance=name), ProjectConfig)

    assert instance is None
    assert any("instance" in i.reason for i in issues)


def test_ccpr_version_is_optional_and_defaults_to_none():
    instance, issues = load_dataclass(VALID_FILES, ProjectConfig)

    assert issues == []
    assert instance.ccpr_version is None


def test_a_pep_440_ccpr_version_loads():
    instance, issues = load_dataclass({**VALID_FILES, "ccpr_version": "0.4.1.dev3"}, ProjectConfig)

    assert issues == []
    assert instance.ccpr_version == "0.4.1.dev3"


def test_an_unparseable_ccpr_version_is_rejected_naming_the_value():
    instance, issues = load_dataclass({**VALID_FILES, "ccpr_version": "banane"}, ProjectConfig)

    assert instance is None
    assert any("ccpr_version" in i.reason and "'banane'" in i.reason for i in issues)


def _backlog_review_config(backlog_review):
    data = {"version": 1, "work_items": {"provider": "files"}, "companion_level": "phase"}
    if backlog_review is not None:
        data["backlog_review"] = backlog_review
    return load_dataclass(data, ProjectConfig)


def test_backlog_review_asks_without_milestone_when_the_section_is_unset():
    config, issues = _backlog_review_config(None)

    assert issues == []
    assert config.backlog_review.ask_without_milestone is True


def test_backlog_review_asks_without_milestone_when_the_key_is_unset():
    config, issues = _backlog_review_config({})

    assert issues == []
    assert config.backlog_review.ask_without_milestone is True


def test_backlog_review_loads_ask_without_milestone_false_and_true():
    for value in (False, True):
        config, issues = _backlog_review_config({"ask_without_milestone": value})

        assert issues == []
        assert config.backlog_review.ask_without_milestone is value


def test_backlog_review_rejects_a_non_bool_ask_without_milestone():
    for value in ("false", 0, None):
        _, issues = _backlog_review_config({"ask_without_milestone": value})

        assert [issue.field_path for issue in issues] == ["backlog_review.ask_without_milestone"], value


def test_backlog_review_rejects_an_unknown_key():
    _, issues = _backlog_review_config({"ask_without_milestones": False})

    assert [issue.field_path for issue in issues] == ["backlog_review.ask_without_milestones"]


def _skip_unchanged_config(value, commands=None):
    data = {**VALID_FILES, "commands": commands or {"tests": "pytest -q", "lint": "ruff check ."}}
    if value is not None:
        data["skip_unchanged_commands"] = value
    return load_dataclass(data, ProjectConfig)


def test_skip_unchanged_commands_loads_a_list_of_command_names():
    config, issues = _skip_unchanged_config(["tests"])

    assert issues == []
    assert config.skip_unchanged_commands == ["tests"]


def test_skip_unchanged_commands_is_unset_by_default():
    config, issues = _skip_unchanged_config(None)

    assert issues == []
    assert config.skip_unchanged_commands is None


def test_skip_unchanged_commands_naming_an_unknown_command_is_invalid():
    config, issues = _skip_unchanged_config(["tests", "deploy"])

    assert config is None
    assert [i.field_path for i in issues] == ["<root>"]
    assert "skip_unchanged_commands: 'deploy' is not a command in `commands`" in issues[0].reason


def test_skip_unchanged_commands_without_a_commands_section_is_invalid():
    data = {**VALID_FILES, "skip_unchanged_commands": ["tests"]}

    config, issues = load_dataclass(data, ProjectConfig)

    assert config is None
    assert "skip_unchanged_commands: 'tests' is not a command in `commands`" in issues[0].reason


@pytest.mark.parametrize("value", ["tests", {"tests": True}, [1], [["tests"]]])
def test_skip_unchanged_commands_that_is_not_a_list_of_strings_is_invalid(value):
    config, issues = _skip_unchanged_config(value)

    assert config is None
    assert any(i.field_path.startswith("skip_unchanged_commands") for i in issues)
