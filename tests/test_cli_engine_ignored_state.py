"""A project whose git ignores `.ccpr-state/` is refused by every command that
commits engine state: exit 1, the path and the rule named, nothing committed.
"""

import re
import subprocess
from pathlib import Path

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, git, make_project, run_ccpr
from _engine_test_helpers import commit_all

REPO_ROOT = Path(__file__).resolve().parent.parent

_REFUSAL = (
    r"cannot commit \.ccpr-state/\S+: git ignores it \(\.gitignore:1: \.ccpr-state/\); "
    r"ccpr's engine state under \.ccpr-state/ must be committed -- remove that rule and run the command again; "
    r"nothing was committed"
)

_ENTRY = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""


def _ignore_the_state(project_root):
    (project_root / ".gitignore").write_text(".ccpr-state/\n", encoding="utf-8")
    commit_all(project_root, "ignore the state")


def _remove_the_rule(project_root):
    (project_root / ".gitignore").write_text("", encoding="utf-8")
    commit_all(project_root, "stop ignoring the state")


def _head(project_root):
    return git(project_root, "rev-parse", "HEAD").strip()


def _tracked(project_root):
    return git(project_root, "ls-files", "-z", "--", ".ccpr-state").split("\0")


def _refused(result):
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert re.search(_REFUSAL, result.stderr), result.stderr


def test_runs_start_is_refused_leaves_no_run_file_and_works_after_the_rule_is_removed(tmp_path):
    project_root = make_project(tmp_path)
    _ignore_the_state(project_root)
    before = _head(project_root)

    result = run_ccpr(project_root, "runs", "start", "bugfix")

    _refused(result)
    assert "failed in" not in result.stderr
    assert list((project_root / ".ccpr-state" / "runs").glob("*.md")) == []
    assert _head(project_root) == before
    assert git(project_root, "for-each-ref", "refs/ccpr/baselines") == ""
    _remove_the_rule(project_root)
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0


def test_inbox_ingest_is_refused_and_commits_the_entry_once_the_rule_is_removed(tmp_path):
    project_root = make_project(tmp_path)
    _ignore_the_state(project_root)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "finding.md").write_text(_ENTRY, encoding="utf-8")
    before = _head(project_root)

    result = run_ccpr(project_root, "inbox", "ingest")

    _refused(result)
    assert re.fullmatch(rf"ccpr inbox: error: {_REFUSAL}\n", result.stderr), result.stderr
    assert _head(project_root) == before
    assert [p for p in _tracked(project_root) if p] == []
    _remove_the_rule(project_root)
    assert run_ccpr(project_root, "inbox", "ingest").returncode == 0
    assert [p for p in _tracked(project_root) if p.startswith(".ccpr-state/inbox/entries/")] != []


def test_inbox_ingest_of_an_invalid_file_is_refused_while_a_rule_hides_its_reason_file(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / ".gitignore").write_text(".ccpr-state/inbox/rejected/*.reason\n", encoding="utf-8")
    commit_all(project_root, "ignore the reason files")
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "bad.md").write_text("no frontmatter here\n", encoding="utf-8")
    before = _head(project_root)

    result = run_ccpr(project_root, "inbox", "ingest")

    assert result.returncode == 1, (result.stdout, result.stderr)
    assert re.search(
        r"cannot commit \.ccpr-state/inbox/rejected/bad\.md\.reason: git ignores it "
        r"\(\.gitignore:1: \.ccpr-state/inbox/rejected/\*\.reason\)",
        result.stderr,
    ), result.stderr
    assert _head(project_root) == before
    (project_root / ".gitignore").write_text("", encoding="utf-8")
    commit_all(project_root, "stop ignoring the reason files")
    second = run_ccpr(project_root, "inbox", "ingest")
    assert second.returncode == 0, (second.stdout, second.stderr)
    assert ".ccpr-state/inbox/rejected/bad.md.reason" in _tracked(project_root)


def test_inbox_resolve_is_refused_with_only_the_refusal_message(tmp_path):
    project_root = make_project(tmp_path)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "finding.md").write_text(_ENTRY, encoding="utf-8")
    assert run_ccpr(project_root, "inbox", "ingest").returncode == 0
    entry_id = Path(git(project_root, "ls-files", "--", ".ccpr-state/inbox/entries").split()[0]).stem
    _ignore_the_state(project_root)
    before = _head(project_root)

    result = run_ccpr(project_root, "inbox", "resolve", entry_id, "--reject", "not needed")

    _refused(result)
    assert re.fullmatch(rf"ccpr inbox: error: {_REFUSAL}\n", result.stderr), result.stderr
    assert _head(project_root) == before


def test_init_is_refused_when_the_state_directory_is_ignored(tmp_path):
    project_root = make_project(tmp_path)
    _ignore_the_state(project_root)
    before = _head(project_root)

    result = subprocess.run(  # init reads the packaged hook data, which the project's ccpr copy lacks
        ccpr_argv("init", "--project", str(project_root), "--non-interactive"),
        capture_output=True,
        text=True,
        env=ccpr_env(REPO_ROOT / "src"),
    )

    _refused(result)
    assert "could not commit the state directories" in result.stderr
    assert _head(project_root) == before


def test_item_add_with_the_files_provider_is_refused_when_the_state_directory_is_ignored(tmp_path):
    project_root = make_project(tmp_path)
    _ignore_the_state(project_root)
    before = _head(project_root)

    result = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "low")

    _refused(result)
    assert _head(project_root) == before


def test_a_run_update_is_refused_and_the_run_file_stays_as_committed(tmp_path):
    project_root = make_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0
    _ignore_the_state(project_root)
    run_file = next((project_root / ".ccpr-state" / "runs").glob("bugfix-*.md"))
    before = _head(project_root)

    result = run_ccpr(project_root, "step", "done", "investigate")

    _refused(result)
    assert _head(project_root) == before
    assert run_file.read_text(encoding="utf-8") == git(project_root, "show", f"HEAD:.ccpr-state/runs/{run_file.name}")


def test_inbox_ingest_ignores_an_unrelated_file_that_a_global_excludes_file_hides(tmp_path):
    project_root = make_project(tmp_path)
    global_excludes = tmp_path / "global-excludes"
    global_excludes.write_text(".DS_Store\n", encoding="utf-8")
    git(project_root, "config", "core.excludesFile", str(global_excludes))
    entries = project_root / ".ccpr-state" / "inbox" / "entries"
    entries.mkdir(parents=True, exist_ok=True)
    (entries / ".DS_Store").write_text("noise", encoding="utf-8")
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "finding.md").write_text(_ENTRY, encoding="utf-8")

    result = run_ccpr(project_root, "inbox", "ingest")

    assert result.returncode == 0, (result.stdout, result.stderr)
    tracked = [p for p in _tracked(project_root) if p.startswith(".ccpr-state/inbox/entries/")]
    assert len(tracked) == 1 and tracked[0].endswith(".md")


def test_inbox_ingest_with_nothing_new_is_still_refused_when_the_tracked_state_is_ignored(tmp_path):
    # guard of current behaviour: the refusal also applies when there is nothing new to commit
    project_root = make_project(tmp_path)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "finding.md").write_text(_ENTRY, encoding="utf-8")
    assert run_ccpr(project_root, "inbox", "ingest").returncode == 0
    _ignore_the_state(project_root)
    before = _head(project_root)

    result = run_ccpr(project_root, "inbox", "ingest")

    _refused(result)
    assert _head(project_root) == before
