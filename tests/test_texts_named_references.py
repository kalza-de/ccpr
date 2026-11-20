"""Phases, steps and recipes are named in the shipped texts, never by their data-relative path."""

import re
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "src/ccpr/data"

NAMED_REFERENCES = [
    ("phases/fix/manifest.md", 'test first" rule (see the `bugfix` recipe) is enforced here, not'),
    ("phases/inbox-sight/sight.md", "(see the `constitution` step of the `setup` phase), not a legal regime and not a"),
    (
        "phases/inbox-sight/transfer.md",
        '- "An instinct follows the `reflect` step of the `retro` phase: its rules, targets and commit form apply unchanged."',
    ),
    (
        "phases/inbox-sight/transfer.md",
        "reused. No file yet: create it as the `constitution` step of the `setup` phase shows. It",
    ),
    ("phases/p3-architecture/manifest.md", "steps of the `specialize` phase (its manifest), last on"),
    (
        "phases/test-env/configure.md",
        "3. Commands, with the reconfigure flow of the `write` step of the `setup` phase. Build",
    ),
    ("phases/p4-planning/manifest.md", "phase (its manifest), last on purpose: the reflection"),
    ("phases/p6-qa/manifest.md", "`retro` phase (its manifest): the reflection on"),
    (
        "phases/p6-qa/manifest.md",
        "the manifest of the `holistic-review` phase). The judge has no shell, so at gate time",
    ),
    ("phases/retro/reflect.md", "the `apply` step of the `specialize` phase): the heading goes below"),
    (
        "phases/review/manifest.md",
        "`.ccpr-docs/bugfix/{run}-triage.md` (see the manifest of the `triage` phase), never",
    ),
    (
        "phases/review/manifest.md",
        'Same check as in the manifest of the `holistic-review` phase ("The constitution check"), over the review range: no baseline rule (`B<n>`) and no **Must** rule of the',
    ),
    ("phases/review/manifest.md", "the manifest of the `holistic-review` phase): the point isn't a different"),
    ("phases/setup/check.md", "definition of done -- see the `project-setup` recipe's \"Definition"),
    ("phases/setup/commit.md", "criterion of the definition of done, see the `project-setup` recipe."),
    (
        "phases/setup/constitution.md",
        "the `apply` step of the `specialize` phase: show the rule as one sentence (at most 200",
    ),
    ("phases/setup/manifest.md", "the manifest of the `specialize` phase). Every step is the orchestrator's own"),
    ("phases/setup/manifest.md", "gate. See the `project-setup` recipe for why the definition of done"),
    (
        "phases/triage/reproduce.md",
        '- "Do not implement a fix here. Triage reproduces, diagnoses and classifies; the `implement` step of the `fix` phase is where the actual change happens, in a later phase, by a different agent."',
    ),
    (
        "recipes/bugfix.md",
        "(see the manifest of the `triage` phase): `bug` continues to `fix` once the open decisions of the triage note are answered; both",
    ),
    ("recipes/inbox-triage.md", "(see the manifest of the `retro` phase)."),
    ("recipes/project-setup.md", "regulatory, ...). See the `ask` step of the `setup` phase for the exact list and"),
    ("recipes/project-setup.md", "see the manifest of the `specialize` phase."),
    ("recipes/project-setup.md", "their ids never reused. See the `constitution` step of the `setup` phase."),
    ("recipes/project-setup.md", "evidence. See the `commit` step of the `setup` phase."),
    ("recipes/project-setup.md", "`--dry-run` pass is not optional -- see the `write` step of the `setup` phase."),
    ("recipes/software-project.md", "the manifest of the `p0-discovery` phase."),
    ("recipes/software-project.md", "the manifest of the `p1-concept` phase."),
    ("recipes/software-project.md", "the manifest of the `p2-validation` phase."),
    ("recipes/software-project.md", "the manifest of the `p3-architecture` phase."),
    ("recipes/software-project.md", "result is `.ccpr-docs/project/ux.md`. See the manifest of the `p3-ux` phase."),
    ("recipes/software-project.md", "the manifest of the `p3-security` phase."),
    ("recipes/software-project.md", "the manifest of the `p4-planning` phase."),
    ("recipes/software-project.md", "the manifest of the `p6-qa` phase."),
]


@pytest.mark.parametrize(("document", "phrase"), NAMED_REFERENCES)
def test_the_text_names_the_phase_step_or_recipe_instead_of_its_data_path(document, phrase):
    text = " ".join((DATA / document).read_text(encoding="utf-8").split())

    assert phrase in text


DATA_RELATIVE_PATH = re.compile(r"(?<![\w./-])(?:phases/[\w{}<>-]+/[\w{}<>-]+\.md|recipes/[\w{}<>-]+\.md)")

REPO_ROOT = DATA.parent.parent.parent


def test_no_shipped_text_names_a_phase_step_or_recipe_by_its_data_path():
    found = [
        f"{path.relative_to(REPO_ROOT)}: {match.group(0)}"
        for path in sorted(DATA.rglob("*.md"))
        for match in DATA_RELATIVE_PATH.finditer(path.read_text(encoding="utf-8"))
    ]

    assert found == []


@pytest.mark.parametrize(
    "text",
    [
        "phases/fix/implement.md",
        "`phases/<p>/<s>.md`",
        "recipes/bugfix.md",
        "(see phases/fix/implement.md)",
        "See recipes/bugfix.md.",
    ],
)
def test_the_data_path_pattern_matches_a_data_relative_path(text):
    assert DATA_RELATIVE_PATH.search(text)


@pytest.mark.parametrize(
    "text",
    [
        ".ccpr-custom/recipes/change.md",
        ".ccpr-custom/phases/change-build/build.md",
        "src/ccpr/data/phases/fix/implement.md",
    ],
)
def test_the_data_path_pattern_ignores_a_path_that_continues_a_longer_one(text):
    assert DATA_RELATIVE_PATH.search(text) is None
