"""The shared `test-env` steps and the phases and recipes that use them: the
structure that makes P4 and the bugfix `fix` phase check for a test environment
before they need one. What the step documents say is pinned in
`test_texts_test_env.py`.
"""

import pytest

from ccpr.paths import data_root
from ccpr.resolver import resolve
from ccpr.schema.document import load_markdown_document
from ccpr.schema.phase import PhaseManifest

PHASES_DIR = data_root() / "phases"
RECORD_FILE = ".ccpr-docs/test-env/{run}-test-env.md"


@pytest.fixture(scope="module")
def resolution():
    result = resolve(data_root())
    assert result.errors == []
    return result


def _manifest(phase):
    result = load_markdown_document(PHASES_DIR / phase / "manifest.md", PhaseManifest)
    assert result.ok
    return result.document


def test_the_test_env_container_has_two_steps_devops_and_the_config_exception():
    manifest = _manifest("test-env")

    assert manifest.id == "test-env"
    assert manifest.steps == ["ensure", "configure"]
    assert manifest.team == ["devops"]
    assert manifest.may_change == ["ccpr.config.yml"]


def test_the_test_env_container_declares_the_record_file_and_no_exit_criterion():
    manifest = _manifest("test-env")

    assert manifest.outputs == [RECORD_FILE]
    assert manifest.exit == []


def test_ensure_is_devops_work_and_configure_is_the_orchestrators():
    from ccpr.schema.frontmatter import extract_frontmatter

    import yaml

    agents = {}
    for step in ("ensure", "configure"):
        text = (PHASES_DIR / "test-env" / f"{step}.md").read_text(encoding="utf-8")
        agents[step] = yaml.safe_load(extract_frontmatter(text).text)["agent"]

    assert agents == {"ensure": "devops", "configure": "orchestrator"}


def test_p4_planning_checks_the_test_environment_between_setup_and_create_items(resolution):
    entry = resolution.recipe("software-project").entry("p4-planning")

    assert [s.id for s in entry.steps] == [
        "backlog",
        "setup",
        "test-env/ensure",
        "test-env/configure",
        "create-items",
        "retro/reflect",
    ]
    assert RECORD_FILE in entry.manifest.outputs


def test_the_bugfix_fix_phase_checks_the_test_environment_before_implement(resolution):
    entry = resolution.recipe("bugfix").entry("fix")

    assert entry.manifest.steps == ["test-env/ensure", "test-env/configure", "implement"]
    assert RECORD_FILE in entry.manifest.outputs
    assert entry.manifest.may_change == ["ccpr.config.yml"]


def test_the_bugfix_recipe_puts_devops_into_the_fix_team(resolution):
    entry = resolution.recipe("bugfix").entry("fix")

    assert entry.team == ["senior-developer", "devops"]
