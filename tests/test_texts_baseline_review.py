"""The baseline rules (`B<n>`) in the step texts, recipes and handbook: the review phases check them next to the
constitution, they reach every reviewer through its start context (the SubagentStart hook), and the constitution
step no longer asks what the baseline already covers. Each claim is pinned by presence, flattened whitespace,
exactly once, on the file that makes it.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "src" / "ccpr" / "data"
PHASES = DATA / "phases"
HANDBOOK = ROOT / "docs" / "handbook"

CHECK_START = "no baseline rule (B<n>) and no Must rule of .claude/rules/constitution.md is broken by"
NO_FILE = "a project with no such file is checked against the baseline rules only"
HAND_OVER = "The baseline rules (`B<n>`) need no hand-over: they are in the judge's start context."
NO_BASELINE_REVIEWER = (
    "If your start context holds no baseline rules, or a line saying they are unavailable, say so in your report "
    "and do not pass the baseline check."
)
NO_BASELINE_JUDGE = (
    "If that judge's start context holds no baseline rules, or a line saying they are unavailable, it must say so "
    "in its verdict and must not pass the baseline check."
)
START_CONTEXT = "The baseline rules are not handed over: `code-reviewer` has them in its start context."

CLAIMS = [
    # the criterion of every review phase
    (PHASES / phase / "manifest.md", claim)
    for phase in ("review", "holistic-review", "p3-architecture", "p5-sprint", "p6-qa")
    for claim in (CHECK_START, NO_FILE)
] + [
    # review manifest
    (
        PHASES / "review/manifest.md",
        "The baseline rules (`B<n>`) that ccpr ships are checked by the same criterion, with or without a "
        "constitution file;",
    ),
    (
        PHASES / "review/manifest.md",
        "they reach the judge in its start context, so the orchestrator does not hand them over.",
    ),
    (
        PHASES / "review/manifest.md",
        "No constitution file: only the baseline rules are checked (plain text in the `check`, criteria have no "
        "conditional form).",
    ),
    (
        PHASES / "review/manifest.md",
        "A Critical finding that breaks a baseline rule (`B<n>`) is never overruled either, on the same terms.",
    ),
    (PHASES / "review/manifest.md", "or a broken baseline or Must rule (`exit[2]`)"),
    # holistic-review manifest
    (
        PHASES / "holistic-review/manifest.md",
        "The baseline rules (`B<n>`) that ccpr ships bind every project and the project cannot weaken them:",
    ),
    (
        PHASES / "holistic-review/manifest.md",
        "the same criterion checks that none is broken, by the diff and by the commit messages, with or without a "
        "constitution file.",
    ),
    (
        PHASES / "holistic-review/manifest.md",
        "They reach the judge in its start context, so the orchestrator does not hand them over.",
    ),
    (
        PHASES / "holistic-review/manifest.md",
        '"A project with no such file is checked against the baseline rules only" is plain text in the `check`, '
        "not a mechanism:",
    ),
    # p3-architecture manifest
    (PHASES / "p3-architecture/manifest.md", "The baseline rules (`B<n>`) that ccpr ships bind the design too:"),
    (
        PHASES / "p3-architecture/manifest.md",
        "the same criterion checks that no decision in `architecture.md` breaks one, with or without a "
        "constitution file, and they reach the judge in its start context.",
    ),
    (
        PHASES / "p3-architecture/manifest.md",
        "No constitution file: only the baseline rules are checked (plain text in the `check`, criteria have no "
        "conditional form).",
    ),
    # p5-sprint and p6-qa manifests
    (
        PHASES / "p5-sprint/manifest.md",
        'says explicitly "no constitution file" (then only the baseline rules are checked).',
    ),
    (PHASES / "p5-sprint/manifest.md", HAND_OVER),
    (
        PHASES / "p6-qa/manifest.md",
        'says explicitly "no constitution file" (then only the baseline rules are checked).',
    ),
    (PHASES / "p6-qa/manifest.md", HAND_OVER),
    # review/review.md
    (
        PHASES / "review/review.md",
        "- The baseline rules (`B<n>`) that ccpr ships are in your start context, and they apply with or without a "
        "constitution file:",
    ),
    (PHASES / "review/review.md", "does the diff or a commit message break one of them?"),
    (
        PHASES / "review/review.md",
        "A broken baseline rule is a Critical finding naming the rule id (`B<n>`).",
    ),
    (PHASES / "review/review.md", START_CONTEXT),
    (
        PHASES / "review/review.md",
        "A Critical finding that breaks a baseline rule is never offered for overruling and is always fixed.",
    ),
    (
        PHASES / "review/review.md",
        "A Critical finding of this kind that breaks a baseline rule is never offered and is always fixed too.",
    ),
    (
        PHASES / "review/review.md",
        "The baseline rules need no hand-over: that judge has them in its start context and checks them by id "
        "(`B<n>`), with or without a constitution file.",
    ),
    (PHASES / "review/review.md", NO_BASELINE_REVIEWER),
    (PHASES / "review/review.md", NO_BASELINE_JUDGE),
    # holistic-review/review.md
    (PHASES / "holistic-review/review.md", START_CONTEXT),
    (
        PHASES / "holistic-review/review.md",
        "The baseline rules (`B<n>`) that ccpr ships are in your start context: check the diff and the commit "
        "messages against them too, with or without a constitution file;",
    ),
    (
        PHASES / "holistic-review/review.md",
        "a broken baseline rule is a Critical finding naming the rule id (`B<n>`).",
    ),
    (
        PHASES / "holistic-review/review.md",
        "The baseline rules need no hand-over: that judge has them in its start context and checks them by id "
        "(`B<n>`).",
    ),
    (PHASES / "holistic-review/review.md", NO_BASELINE_REVIEWER),
    (PHASES / "holistic-review/review.md", NO_BASELINE_JUDGE),
    # address-findings.md
    (
        PHASES / "review/address-findings.md",
        "A Critical finding that breaks a baseline rule (`B<n>`) is always fixed, whatever the briefing carries.",
    ),
    (
        PHASES / "review/address-findings.md",
        "A Critical finding that breaks a baseline rule (`B<n>`) is always fixed in the same way.",
    ),
    # recipes
    (
        DATA / "recipes/change.md",
        "A Critical finding that breaks a baseline rule (`B<n>`) is never resolved that way either.",
    ),
    (
        DATA / "recipes/bugfix.md",
        "A Critical finding that breaks a baseline rule (`B<n>`) is never resolved that way either.",
    ),
    (
        DATA / "recipes/change.md",
        "`code-reviewer` re-checks, including the baseline rules and the project constitution.",
    ),
    # setup/constitution.md
    (
        PHASES / "setup/constitution.md",
        "The baseline rules ccpr ships (no secret in a committed file or commit message; personal data in "
        "user-local files only) already apply to every project:",
    ),
    (PHASES / "setup/constitution.md", "they are not asked here and not copied into the file."),
    (
        PHASES / "setup/constitution.md",
        "the review phases check that no baseline rule and no Must rule is broken.",
    ),
    # handbook: project-setup
    (
        HANDBOOK / "recipes/project-setup.md",
        "- The baseline rules that ccpr ships already apply to every project: no secret in a committed file or "
        "commit message, and personal data such as tracker logins only in user-local files.",
    ),
    (HANDBOOK / "recipes/project-setup.md", "They are not asked and not copied into the file."),
    (
        HANDBOOK / "recipes/project-setup.md",
        "every subagent gets the baseline rules and these rules at start.",
    ),
    (
        HANDBOOK / "recipes/project-setup.md",
        "Review steps check that no baseline rule and no Must rule is broken.",
    ),
    # handbook: bugfix
    (
        HANDBOOK / "recipes/bugfix.md",
        "A Critical finding that breaks a baseline rule is not offered for overruling either and is always fixed.",
    ),
    (
        HANDBOOK / "recipes/bugfix.md",
        "- a fresh `code-reviewer` confirms no baseline rule and no **Must** rule of "
        "`.claude/rules/constitution.md` is broken by the diff or by a commit message",
    ),
    (
        HANDBOOK / "recipes/bugfix.md",
        "(without a constitution file it checks the baseline rules only).",
    ),
    # handbook: software-project
    (
        HANDBOOK / "recipes/software-project.md",
        "The architecture gate and the gates of P5 and P6 check that no baseline rule is broken.",
    ),
    (
        HANDBOOK / "recipes/software-project.md",
        "If the project has a constitution in `.claude/rules/constitution.md` (written by you), they check that no "
        "**Must** rule is broken too;",
    ),
    (HANDBOOK / "recipes/software-project.md", "without the file only the baseline rules are checked."),
    # handbook: storage
    (
        HANDBOOK / "storage.md",
        "| `src/ccpr/data/baseline/rules.md` | The baseline rules `B<n>` that every project gets and cannot weaken. "
        "The `SubagentStart` hook hands them to every subagent. |",
    ),
    (
        HANDBOOK / "storage.md",
        "| Subagent start | Gives each subagent the baseline rules and the constitution rules and points it to its "
        "step document |",
    ),
]

INTRO_BOTH = "no baseline rule (`B<n>`) and no **Must** rule"

CLAIMS += [
    (PHASES / phase / "manifest.md", INTRO_BOTH)
    for phase in ("holistic-review", "p3-architecture", "p5-sprint", "p6-qa")
]
CLAIMS += [
    (
        PHASES / "review/manifest.md",
        "over the review range: no baseline rule (`B<n>`) and no **Must** rule of the project's "
        "`.claude/rules/constitution.md` is broken",
    ),
]
GONE_INTRO = [
    (PHASES / phase / "manifest.md", "that no **Must** rule is broken")
    for phase in ("holistic-review", "p3-architecture", "p5-sprint", "p6-qa")
]

ADR_0005 = HANDBOOK.parent / "adr" / "0005-team-mcp-guards-and-context-hooks.md"

CLAIMS += [
    (
        ADR_0005,
        "`SubagentStart` gives a new subagent the baseline rules (every subagent, read from the package's data root, "
        "so the project cannot weaken them), the project constitution's rules",
    ),
    (
        ADR_0005,
        "No bound run, closed run or no current step: no step pointer, but the baseline rules and the constitution "
        "rules still come.",
    ),
    (
        ADR_0005,
        "a payload without `agent_type`, gets no step pointer.",
    ),
    (
        ADR_0005,
        "A baseline file that cannot be read or holds no rule, or a failing step lookup, is named in the context as "
        "`<part> unavailable: <reason>`",
    ),
    (
        ADR_0005,
        "and does not remove the other parts;",
    ),
    (
        ADR_0005,
        "an unreadable constitution file adds nothing, and an unsafe session id only drops the step pointer;",
    ),
    (
        ADR_0005,
        "a failure of the whole hook leaves stdout empty (the failure line goes to stderr, since stdout must be "
        "valid JSON or empty).",
    ),
    (
        ADR_0005,
        "`SubagentStart`: the baseline and constitution rules only, no step pointer.",
    ),
]

GONE = [
    (ADR_0005, "`SubagentStart`: nothing."),
    (ADR_0005, "or any failure: nothing on stdout"),
    (ADR_0005, "A failure in one part is named in the context as"),
    (HANDBOOK / "recipes/software-project.md", "Without the file that check passes"),
    (PHASES / "setup/constitution.md", "data protection"),
    (PHASES / "setup/constitution.md", "four fixed questions"),
    (PHASES / "setup/constitution.md", "secret handling"),
    (PHASES / "setup/constitution.md", "e.g. secrets"),
    (DATA / "recipes/project-setup.md", "four fixed questions"),
    (HANDBOOK / "recipes/project-setup.md", "four fixed questions"),
    (HANDBOOK / "recipes/project-setup.md", "Answer four questions"),
    (PHASES / "setup/constitution.md", "three fixed questions"),
    (DATA / "recipes/project-setup.md", "three fixed questions"),
    (HANDBOOK / "recipes/project-setup.md", "three fixed questions"),
    (HANDBOOK / "recipes/project-setup.md", "Answer three questions"),
    (PHASES / "setup/constitution.md", "Do not ask about secrets"),
]


GONE += GONE_INTRO


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


@pytest.mark.parametrize("path, claim", CLAIMS, ids=[f"{p.parent.name}/{p.name}:{c[:40]}" for p, c in CLAIMS])
def test_the_text_says(path, claim):
    assert _flat(path).count(claim) == 1


@pytest.mark.parametrize("path, stale", GONE, ids=[f"{p.parent.name}/{p.name}:{s}" for p, s in GONE])
def test_the_text_no_longer_says(path, stale):
    assert stale not in _flat(path)
