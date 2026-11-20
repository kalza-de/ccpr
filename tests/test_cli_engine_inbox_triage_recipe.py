"""End-to-end: resolve and walk the real, shipped `inbox-triage` recipe
(IC-30) -- not a fixture copy -- through the real `python -m ccpr` entry point as a
subprocess, with a finding seeded into the inbox.
"""

from ccpr.paths import data_root
import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, SHIPPED_DATA_ROOT, make_project, run_ccpr

_FINDING = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details.
"""

_PHASE_STEPS = ["ingest", "sight", "decide", "transfer"]
_RETRO_SECTIONS = ["What happened", "Went well", "Went wrong", "Instincts", "Proposals"]


def _make_real_project(tmp_path):
    return make_project(tmp_path, config=DEFAULT_CONFIG, source_root=SHIPPED_DATA_ROOT)


def _seed_finding(project_root):
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "finding.md").write_text(_FINDING, encoding="utf-8")


def _do_all_phase_steps(project_root):
    for step in _PHASE_STEPS:
        assert run_ccpr(project_root, "step", "done", step).returncode == 0


def _write_retro_report_and_reflect(project_root):
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["phase"] == "retro"
    report = project_root / ".ccpr-docs" / "retros" / f"{status['run']}-retro-{status['iteration']}.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n\n".join(f"## {s}\n\ncontent." for s in _RETRO_SECTIONS) + "\n", encoding="utf-8")
    assert run_ccpr(project_root, "step", "done", "reflect").returncode == 0
    assert run_ccpr(project_root, "gate", "--non-interactive", "--json").returncode == 0


def _confirm_phase_gate(project_root):
    passed = run_ccpr(project_root, "gate-manual", "--judge", "exit[1]=pass", "--non-interactive", "--json")
    assert passed.returncode == 0
    assert json.loads(passed.stdout)["verdict"] == "passed"


def test_inbox_triage_recipe_walks_start_to_close_via_the_cli(tmp_path):
    project_root = _make_real_project(tmp_path)
    _seed_finding(project_root)

    started = run_ccpr(project_root, "runs", "start", "inbox-triage", "--json")
    assert started.returncode == 0
    run_state = json.loads(started.stdout)
    assert (run_state["recipe"], run_state["phase"]) == ("inbox-triage", "inbox-sight")

    next_action = json.loads(run_ccpr(project_root, "next", "--json").stdout)
    assert (next_action["type"], next_action["steps"]) == ("run_steps", ["ingest"])
    assert next_action["agents"] == {"ingest": "orchestrator"}

    # The orchestrator's `ingest` step.
    assert run_ccpr(project_root, "inbox", "ingest").returncode == 0
    [entry] = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["entries"]
    entry_id = entry["fingerprint"]
    _do_all_phase_steps(project_root)

    # An open entry holds the gate back.
    blocked = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    report = json.loads(blocked.stdout)
    assert report["verdict"] != "passed"
    inbox_result = next(c for c in report["criteria"] if c["type"] == "inbox")
    assert inbox_result["status"] == "fail"
    assert entry_id in inbox_result["detail"]
    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["phase"] == "inbox-sight"

    # The orchestrator's `transfer` step: the human decided on a work item.
    assert run_ccpr(project_root, "inbox", "resolve", entry_id, "--ref", "IC-99").returncode == 0
    _confirm_phase_gate(project_root)

    _write_retro_report_and_reflect(project_root)

    # The DoD is the same inbox check, evaluated on its own and passing.
    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]["type"] == "dod_due"
    closed = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert closed.returncode == 0
    assert json.loads(closed.stdout)["verdict"] == "passed"
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_inbox_triage_dod_fails_when_an_entry_is_opened_after_the_phase_gate(tmp_path):
    project_root = _make_real_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "inbox-triage").returncode == 0
    _do_all_phase_steps(project_root)
    _confirm_phase_gate(project_root)
    _write_retro_report_and_reflect(project_root)

    _seed_finding(project_root)
    run_ccpr(project_root, "inbox", "ingest")
    closed = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    assert closed.returncode == 1
    failing = [c for c in json.loads(closed.stdout)["criteria"] if c["status"] == "fail"]
    assert [c["type"] for c in failing] == ["inbox"]


def test_inbox_triage_rejects_a_work_item(tmp_path):
    project_root = _make_real_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "inbox-triage", "--work-item", "SOME-1")

    assert result.returncode == 1
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


# --- the fourth target: a constitution rule (IC-117) --------------------------


def _doc(*parts):
    return " ".join((data_root().joinpath(*parts)).read_text(encoding="utf-8").split())


def test_sight_proposes_the_constitution_rule_as_one_of_four_targets():
    text = _doc("phases", "inbox-sight", "sight.md")

    assert "work item, instinct, constitution rule, rejected" in text
    assert "Must or Should" in text


def test_sight_reads_the_packages_baseline_rules_and_does_not_propose_a_rule_that_only_repeats_one():
    text = _doc("phases", "inbox-sight", "sight.md")

    assert "Read `.claude/rules/constitution.md` and the package's `src/ccpr/data/baseline/rules.md` first" in text
    assert "so a rule that exists already is not proposed again" in text
    assert "A rule that only repeats a baseline rule is not proposed as a constitution rule" in text
    assert 'the entry is proposed as rejected with the reason "the baseline covers it"' in text


def test_decide_notes_the_rule_sentence_and_level_for_a_constitution_rule():
    text = _doc("phases", "inbox-sight", "decide.md")

    assert "constitution rule" in text
    assert "Must or Should" in text


def test_transfer_writes_the_confirmed_rule_with_the_next_free_id_in_its_own_commit_then_resolves():
    text = _doc("phases", "inbox-sight", "transfer.md")

    assert ".claude/rules/constitution.md" in text
    assert "next free id" in text
    assert "never reused" in text
    assert "own commit" in text
    assert "ccpr inbox resolve <entry-id> --ref <commit>" in text


def test_manifest_and_recipe_list_the_constitution_rule_as_a_target():
    for parts in (("phases", "inbox-sight", "manifest.md"), ("recipes", "inbox-triage.md")):
        text = _doc(*parts).lower()

        assert "constitution rule" in text, parts
        assert "three targets" not in text, parts


def test_sight_only_proposes_a_constitution_rule_and_never_writes_it():
    text = _doc("phases", "inbox-sight", "sight.md")

    assert "Never resolve an entry, create a work item or write a constitution rule in this step" in text
