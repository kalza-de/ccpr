"""A human may overrule a Critical review finding: the orchestrator asks, the answer is recorded verbatim in the
briefing and in the review report, and `address-findings` leaves a Critical unfixed only on that recorded answer.
Each sentence is pinned by presence only (flattened whitespace, exactly once).
"""

from pathlib import Path

import pytest
import yaml

from ccpr.schema.frontmatter import extract_frontmatter

ROOT = Path(__file__).resolve().parent.parent
PHASE = ROOT / "src" / "ccpr" / "data" / "phases" / "review"
REVIEW = PHASE / "review.md"
ADDRESS = PHASE / "address-findings.md"
MANIFEST = PHASE / "manifest.md"
HANDBOOK = ROOT / "docs" / "handbook" / "recipes" / "bugfix.md"
BUGFIX_RECIPE = ROOT / "src" / "ccpr" / "data" / "recipes" / "bugfix.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


REVIEW_CLAIMS = [
    # the question: only for a Critical, names the finding by location and summary, fixed choices
    "3. If the report's `### Critical` section lists a finding, ask the human, once per Critical finding, whether it "
    "is left unfixed. The question names the finding by its location and summary and offers the choices "
    '"fix it" and "leave it unfixed".',
    # without the answer a Critical is fixed as before
    "Only the human's explicit answer to leave it unfixed overrules a Critical finding; with no question asked, no "
    "answer, or the answer to fix it, the finding is fixed in `address-findings` as before.",
    # a Must break is never offered for overruling
    "A Critical finding that breaks a Must rule of the constitution is never offered for overruling and is always "
    "fixed; the question is asked only for the other Critical findings.",
    # the reason is asked for before it is recorded
    'When the human answers "leave it unfixed", ask for the reason (free text) before recording it.',
    # where the reason is recorded
    "Record the human's reason verbatim in two places: append it to `.ccpr-docs/reviews/<run>-review.md` after the "
    "reviewer's report, under a `### Human decisions` heading that names the finding, so the review gate's judges "
    "see it, and put the finding and the reason in the briefing of `address-findings`.",
    # the exit[1] judge gets the whole report
    "The fresh `code-reviewer` that judges `exit[1]` is handed the whole review report, `### Human decisions` "
    "included, and told so.",
    # a Critical found only by the exit[1] judge after the report
    "A Critical finding that only the fresh `code-reviewer` that judges `exit[1]` finds, after the review report was "
    "written, is treated like a Critical finding in the report: the orchestrator offers it to the human with the "
    'same question, "fix it" and "leave it unfixed".',
    "A Critical finding of this kind that breaks a Must rule of the constitution is never offered and is always fixed.",
    'On "leave it unfixed" the orchestrator asks for the reason and appends it verbatim under `### Human decisions` '
    "in `.ccpr-docs/reviews/<run>-review.md`, naming the finding;",
    "nobody commits that entry by hand, because `ccpr gate` commits the review report, the entry included, before it "
    "records the pass of the review gate, so an uncommitted report does not block the landing.",
    "With no answer or the answer to fix it, the `senior-developer` fixes the finding test-first in follow-up commits "
    "outside any step.",
    "Either way `ccpr gate` then runs again with fresh judges, who are handed the whole report, `### Human "
    "decisions` included.",
]

ADDRESS_CLAIMS = [
    "A Critical finding is left unfixed only when the briefing of this step carries the human's recorded answer to "
    "leave that finding unfixed, with the reason verbatim.",
    "Your own disagreement with a Critical finding does not leave it unfixed.",
    "Disagree with an Important finding? Say so and explain why instead of silently skipping it.",
    "State each such finding and the reason in the step result.",
    "A Critical finding that breaks a Must rule of the constitution is always fixed, whatever the briefing carries.",
    "An Important finding that fails it is not fixed: put one sentence saying why into this step's result (there is "
    "no commit for it) and go on to the next finding. A Critical finding is never left unfixed through this filter, "
    "only through the human's recorded answer in b.",
    "b. A Critical finding is left unfixed only if the briefing of this step carries the human's recorded answer to "
    'leave that very finding unfixed, with the reason verbatim. Then put the finding, the words "left unfixed on the '
    "human's decision\" and the reason verbatim into this step's result (there is no commit for it) and go on to "
    "the next finding. Without that answer for it in the briefing, the Critical is fixed like any other finding "
    "below. A Critical finding that breaks a Must rule of the constitution is always fixed, even if the briefing "
    "carries an answer to leave it unfixed.",
]

MANIFEST_CLAIMS = [
    "## A Critical finding the human overruled",
    "A Critical finding that the report's `### Human decisions` section records as left unfixed on the human's "
    "explicit answer, with the reason verbatim, counts as resolved for `exit[1]`; the criterion text does not "
    "change. The orchestrator hands the fresh judge the whole report, that section included, and says so. A "
    "Critical finding without such a record that the diff still shows is unresolved. A Critical finding that breaks a Must rule of the constitution is never overruled: it stays "
    "unresolved for `exit[1]` and `exit[2]` while the diff shows it, whatever the report records.",
    "The orchestrator then offers a Critical finding that does not break a baseline rule or a Must rule of the "
    "constitution to the human for overruling, as `review.md` says; otherwise it has `senior-developer` fix the finding test-first in "
    "follow-up commits outside any step. The report is not rewritten, except that an overrule is appended under "
    "`### Human decisions`, and `ccpr gate` runs again with fresh judges.",
]

HANDBOOK_CLAIMS = [
    "A human may overrule a Critical finding. The orchestrator asks, naming the finding by its location and "
    "summary, whether it is left unfixed. Only the human's explicit answer to leave it unfixed skips it; the "
    "reason is recorded verbatim in the briefing of the `senior-developer` and in the report under "
    "`### Human decisions`, and the `senior-developer` states it in the step result. Without that answer the "
    "Critical finding is fixed as before, and a Critical finding recorded as overruled counts as resolved for "
    "the gate's check. A Critical finding that breaks a Must rule of the constitution is not offered for overruling and is "
    "always fixed.",
    "This also applies to a Critical finding that only the review gate's fresh judge finds.",
]


@pytest.mark.parametrize("claim", REVIEW_CLAIMS)
def test_review_step_says(claim):
    assert _flat(REVIEW).count(claim) == 1


@pytest.mark.parametrize("claim", ADDRESS_CLAIMS)
def test_address_findings_says(claim):
    assert _flat(ADDRESS).count(claim) == 1


@pytest.mark.parametrize("claim", MANIFEST_CLAIMS)
def test_review_manifest_says(claim):
    assert _flat(MANIFEST).count(claim) == 1


@pytest.mark.parametrize("claim", HANDBOOK_CLAIMS)
def test_handbook_says(claim):
    assert _flat(HANDBOOK).count(claim) == 1


def test_the_old_silent_disagreement_wording_no_longer_lets_a_critical_be_skipped():
    assert "Disagree with a finding? Say so and explain why instead of silently skipping it." not in _flat(ADDRESS)


def _bugfix_dod_critical_check():
    front = extract_frontmatter(BUGFIX_RECIPE.read_text(encoding="utf-8")).text
    checks = [c["check"] for c in yaml.safe_load(front)["dod"] if c.get("by") == "code-reviewer"]
    assert len(checks) == 1
    return " ".join(checks[0].split())


DOD_CLAIMS = [
    # a recorded human decision counts as resolved
    "A Critical finding that the report's `### Human decisions` section records as left unfixed",
    # only on the explicit answer, reason verbatim
    "on the human's explicit answer, with the reason verbatim, counts as resolved.",
    # a Must break is never resolved that way
    "A Critical finding that breaks a Must rule of the constitution is never resolved that way.",
]


@pytest.mark.parametrize("claim", DOD_CLAIMS)
def test_bugfix_dod_check_says(claim):
    assert _bugfix_dod_critical_check().count(claim) == 1
