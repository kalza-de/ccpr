"""The regulatory packs ccpr ships (`gdpr`, `accessibility`).

Reads the real package data root, the one `ccpr config write` resolves packs
from, and the real phase manifests, so a dropped tag, a renamed pack or a lost
`fresh: true` fails here.
"""

from types import SimpleNamespace

from ccpr.engine import gate
from ccpr.paths import data_root
from ccpr.resolver import Source
from ccpr.schema import document
from ccpr.schema.config import ProjectConfig, WorkItemsConfig
from ccpr.schema.criteria import ReviewCriterion
from ccpr.schema.phase import PhaseManifest

PACKS = ("gdpr", "accessibility")

# (tags, type, by, fresh) per criterion index; the order is the gate id.
EXPECTED_CRITERIA = {
    "gdpr": [
        (["security"], "review", "security-master", True),
        (["security"], "review", "security-master", True),
        (["implementation", "review"], "review", "security-master", False),
        (["qa"], "manual", None, False),
    ],
    "accessibility": [
        (["ux"], "review", "qa-tester", False),
        (["implementation", "review"], "review", "ux-designer", False),
        (["qa"], "review", "ux-designer", False),
        (["qa"], "manual", None, False),
    ],
}

EXPECTED_SELECTION = {
    "p3-security": {"gdpr[0]", "gdpr[1]"},
    "p3-ux": {"accessibility[0]"},
    "change-build": {"gdpr[2]", "accessibility[1]"},
    "p5-sprint": {"gdpr[2]", "accessibility[1]"},
    "review": {"gdpr[2]", "accessibility[1]"},
    "holistic-review": {"gdpr[2]", "accessibility[1]"},
    "p6-qa": {"gdpr[3]", "accessibility[2]", "accessibility[3]"},
}


def _phase_manifests():
    phases_dir = data_root() / "phases"
    manifests = []
    for path in sorted(phases_dir.glob("*/manifest.md")):
        result = document.load_markdown_document(path, PhaseManifest)
        assert result.ok, [issue.format() for issue in result.issues]
        manifests.append(result.document)
    assert manifests, "no shipped phase found"
    return manifests


def _selected_ids(manifest):
    resolution = SimpleNamespace(sources=[Source("ccpr", "ccpr", data_root())])
    config = ProjectConfig(
        version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", regulatory=list(PACKS)
    )
    selected = gate._regulatory_criteria(resolution, config, manifest.tags)
    return {criterion_id.removeprefix("regulatory:") for criterion_id, _ in selected}


def test_shipped_packs_load_and_validate():
    for name in PACKS:
        pack = gate.load_regulatory_pack(data_root(), name)

        assert pack.id == name
        actual = []
        for entry in pack.criteria:
            criterion = entry.criterion
            by = getattr(criterion, "by", None)
            fresh = getattr(criterion, "fresh", False)
            actual.append((entry.tags, criterion.type, by, fresh))
        assert actual == EXPECTED_CRITERIA[name]


def test_pack_criteria_selected_per_shipped_phase():
    manifests = _phase_manifests()
    assert set(EXPECTED_SELECTION) <= {manifest.id for manifest in manifests}
    for manifest in manifests:
        expected = EXPECTED_SELECTION.get(manifest.id, set())

        assert _selected_ids(manifest) == expected, manifest.id


def test_in_team_judges_pass_the_team_check_only_because_fresh():
    in_team_checked = []
    for manifest in _phase_manifests():
        for name in PACKS:
            pack = gate.load_regulatory_pack(data_root(), name)
            for i, entry in enumerate(pack.criteria):
                criterion = entry.criterion
                if not isinstance(criterion, ReviewCriterion) or not set(entry.tags) & set(manifest.tags):
                    continue
                if criterion.by in manifest.team:
                    in_team_checked.append((manifest.id, f"{name}[{i}]"))
                    assert criterion.fresh, (manifest.id, name, i)
                else:
                    assert not criterion.fresh, (manifest.id, name, i)

    assert in_team_checked == [("p3-security", "gdpr[0]"), ("p3-security", "gdpr[1]")]


def test_gate_rejects_an_in_team_judge_without_fresh():
    pack = gate.load_regulatory_pack(data_root(), "gdpr")
    security = next(m for m in _phase_manifests() if m.id == "p3-security")
    fresh = pack.criteria[0].criterion
    assert isinstance(fresh, ReviewCriterion) and fresh.fresh
    stale = ReviewCriterion(type="review", by=fresh.by, check=fresh.check, fresh=False)

    def evaluate(criterion):
        return gate._evaluate_criterion("regulatory:gdpr[0]", criterion, None, None, None, team=security.team)

    assert evaluate(fresh).status == "pending"
    rejected = evaluate(stale)
    assert rejected.status == "error"
    assert "must not be a member of the effective team" in rejected.detail


SETUP_DIR = data_root() / "phases" / "setup"


def _shipped_pack_stems():
    stems = {path.stem for path in (data_root() / "regulatory").glob("*.md")}
    assert stems == set(PACKS)
    return stems


def _setup_ask_regulatory_item():
    lines = (SETUP_DIR / "ask.md").read_text(encoding="utf-8").splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("4. **Regulatory**")]
    ends = [i for i, line in enumerate(lines) if line.startswith("5. **Git host**")]
    assert len(starts) == 1 and len(ends) == 1
    assert starts[0] < ends[0]
    return "\n".join(lines[starts[0] : ends[0]])


def test_setup_ask_regulatory_item_names_every_shipped_pack():
    item = _setup_ask_regulatory_item()
    for stem in _shipped_pack_stems():
        assert f"`{stem}`" in item


def test_setup_ask_regulatory_item_refuses_other_pack_names():
    item = " ".join(_setup_ask_regulatory_item().split())
    assert "do not let the human name another one" in item


def test_setup_ask_regulatory_item_accepts_only_packs_config_write_finds():
    item = " ".join(_setup_ask_regulatory_item().split())
    assert (
        "Only pack names that `ccpr config write` can actually find under the "
        "package's `src/ccpr/data/regulatory/*.md` are accepted"
    ) in item


def test_setup_ask_regulatory_item_says_another_name_fails_at_write_time():
    item = " ".join(_setup_ask_regulatory_item().split())
    assert "it would fail at write time" in item


def test_setup_ask_regulatory_item_drops_the_no_pack_guidance():
    item = " ".join(_setup_ask_regulatory_item().split())
    for removed in ("does not exist yet", "created with the first pack", "none are shipped", "say plainly if none"):
        assert removed not in item


def test_setup_write_example_names_every_shipped_pack():
    lines = (SETUP_DIR / "write.md").read_text(encoding="utf-8").splitlines()
    example = [line for line in lines if "regulatory: []" in line]
    assert len(example) == 1
    for stem in _shipped_pack_stems():
        assert stem in example[0]


def test_ux_designer_names_the_pack_wcag_target():
    text = (data_root() / "agents" / "ux-designer.md").read_text(encoding="utf-8")

    assert "WCAG 2.2 AA" in text
    assert "WCAG 2.1" not in text
