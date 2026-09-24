"""Tests for the regulatory pack schema: a named set of extra exit/dod
criteria, activated per-project via `ccpr.config.yml`'s `regulatory`
list and applied to a phase by tag match.
"""

from ccpr.schema.criteria import ManualCriterion
from ccpr.schema.loader import load_dataclass
from ccpr.schema.regulatory import RegulatoryCriterionEntry, RegulatoryPack

VALID_PACK = {
    "id": "gdpr",
    "title": "GDPR",
    "criteria": [
        {
            "tags": ["data-handling"],
            "criterion": {"type": "manual", "check": "personal data processing is documented"},
        }
    ],
}


def test_valid_pack_loads_without_issues():
    instance, issues = load_dataclass(VALID_PACK, RegulatoryPack)

    assert issues == []
    assert instance.id == "gdpr"
    assert instance.criteria == [
        RegulatoryCriterionEntry(
            tags=["data-handling"],
            criterion=ManualCriterion(
                type="manual", check="personal data processing is documented"
            ),
        )
    ]


def test_criterion_entry_accepts_every_criterion_type():
    data = {
        **VALID_PACK,
        "criteria": [
            {"tags": ["a"], "criterion": {"type": "artifact", "path": "docs/x.md"}},
            {"tags": ["b"], "criterion": {"type": "command", "run": "tests"}},
            {"tags": ["c"], "criterion": {"type": "review", "by": "security-master", "check": "ok"}},
            {"tags": ["d"], "criterion": {"type": "manual", "check": "ok"}},
        ],
    }

    instance, issues = load_dataclass(data, RegulatoryPack)

    assert issues == []
    assert len(instance.criteria) == 4


def test_unknown_field_is_rejected():
    data = {**VALID_PACK, "bogus": "nope"}

    instance, issues = load_dataclass(data, RegulatoryPack)

    assert instance is None
    assert any("unknown field" in i.reason for i in issues)
