"""Guard test: nothing but the legacy detection, its tests and the upgrade section names the old layout.

ccpr's project directory is `.ccpr-custom/` and its output documents are under `.ccpr-docs/`. The old
`.ccpr-local/` and the output directories of `docs/` stay only where the legacy refusal is built and
tested and in the "Upgrading to 0.6.0" section of the storage page.
"""

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SCANNED = ("src", "tests", "README.md", "docs/handbook", "docs/concept.md")

OLD_LAYOUT = re.compile(
    r"\.ccpr-local|(?<![\w.-])docs/(?:project|reviews|retros|bugfix|releases|test-env)/",
)

ALLOWED_FILES = frozenset(
    {
        "src/ccpr/legacy_layout.py",
        "src/ccpr/engine/legacy_outputs.py",
        "tests/test_no_legacy_layout_references.py",
        "tests/test_engine_inbox.py",
        "tests/test_docs_dev_setup_install_line.py",
    }
)
ALLOWED_PREFIXES = ("tests/test_legacy_",)

UPGRADE_PAGE = "docs/handbook/storage.md"
UPGRADE_HEADING = "## Upgrading to 0.6.0"


def _tracked_files():
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-z", "--", *SCANNED],
        capture_output=True,
        text=True,
        check=True,
    )
    return [name for name in result.stdout.split("\0") if name]


def _is_allowed(relative_path):
    return relative_path in ALLOWED_FILES or relative_path.startswith(ALLOWED_PREFIXES)


def without_upgrade_section(text):
    """`text` of the storage page with the section "Upgrading to 0.6.0" cut out (up to the next `## ` heading)."""
    start = text.index(UPGRADE_HEADING)
    end = text.find("\n## ", start + 1)
    return text[:start] + (text[end:] if end != -1 else "")


def _offenders(files):
    """`(path, line)` of every reference to the old layout, in a path or in the text of a file."""
    found = []
    for relative_path in files:
        if _is_allowed(relative_path):
            continue
        if OLD_LAYOUT.search(relative_path):
            found.append(f"{relative_path}: the path itself")
        text = (REPO_ROOT / relative_path).read_text(encoding="utf-8", errors="replace")
        if relative_path == UPGRADE_PAGE:
            text = without_upgrade_section(text)
        for number, line in enumerate(text.splitlines(), start=1):
            if OLD_LAYOUT.search(line):
                found.append(f"{relative_path}:{number}: {line.strip()[:100]}")
    return found


def test_no_file_outside_the_allowlist_names_the_old_layout():
    offenders = _offenders(_tracked_files())

    assert not offenders, "Old layout references found:\n" + "\n".join(offenders)


def test_the_allowlist_names_only_files_that_exist_and_still_hold_an_old_reference():
    tracked = set(_tracked_files())
    stale = []
    for name in sorted(ALLOWED_FILES - {"tests/test_no_legacy_layout_references.py"}):
        if name not in tracked or not OLD_LAYOUT.search((REPO_ROOT / name).read_text(encoding="utf-8")):
            stale.append(name)
    assert stale == []


def test_the_upgrade_section_is_cut_out_of_its_page_and_nothing_else_of_the_page_is_allowed(tmp_path):
    page = (REPO_ROOT / UPGRADE_PAGE).read_text(encoding="utf-8")
    assert OLD_LAYOUT.search(page), "the section holds the old names"
    rest = without_upgrade_section(page)

    assert UPGRADE_HEADING not in rest
    assert not OLD_LAYOUT.search(rest)
    assert "\n## See also" in rest


def test_a_new_reference_in_a_handbook_page_is_found(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "docs" / "handbook").mkdir(parents=True)
    (repo / "docs" / "handbook" / "x.md").write_text("see docs/reviews/y.md and .ccpr-local\n", encoding="utf-8")
    monkeypatch.setattr(f"{__name__}.REPO_ROOT", repo)

    found = _offenders(["docs/handbook/x.md"])

    assert len(found) == 1 and found[0].startswith("docs/handbook/x.md:1:")
