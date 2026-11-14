---
id: assign
agent: orchestrator
constraints:
  - "Write an epic or a milestone only on the human's answer; the human decides, you only propose."
  - "Resolve no inbox entry in this run."
---
Find the open items with a missing or stale epic or milestone and let the human assign them. Performed by the orchestrator directly. This step comes after `walk-through`, so items closed there are not asked about. Read the verdicts from `verdicts.md` as `close-clear` does; if the file is gone, stop and tell the human as step 1 of `close-clear` says.

1. Run `ccpr item list --json` and `ccpr milestone list --json` now. If either fails, tell the human its message, write nothing in this step, record in `verdicts.md` that the check did not run, and go on to the `report` step.
2. Among the items whose state is not `done` or `wont-do`, find these four cases. An item can be in several. Record them in `verdicts.md`. Record each item together with its current value of the field: `parent` for the two epic cases, `milestone` for the two milestone cases. An empty current value is recorded as `none`.
   - **Without an epic**: the type is not `epic` and `parent` is empty.
   - **Under a closed epic**: `parent` is an item with the state `done` or `wont-do`. A parent that is missing from the listing is not this case.
   - **Without a milestone**: the type is not `epic` and `milestone` is empty.
   - **In a released milestone**: `milestone` is a name with `released: true`; epics count. A name that is missing from the milestone list is not this case.

   Read `backlog_review.ask_without_milestone` from `ccpr.config.yml`; an absent key counts as `true`. When it is `false`, the case **Without a milestone** is not looked for and nothing is asked about it; record in `verdicts.md` for that case `switched off: backlog_review.ask_without_milestone is false`. The cases **In a released milestone**, **Without an epic** and **Under a closed epic** are checked as before.
3. What is on offer: the open epics, which are the items of type `epic` whose state is not `done` or `wont-do`, and the unreleased milestones. `ccpr item set --milestone` also accepts a released milestone, so only this text keeps one off the offer. A case with no value on offer, or with no items, asks nothing. A project with neither an open epic nor an unreleased milestone is asked nothing. Record in `verdicts.md` for each case with items that was not offered `not offered: <reason>`, the reason being no open epic or no unreleased milestone.
4. Ask one question per case, with one overall list for the case. Print the full list of the case as text first, then ask. Offer the choices as an interactive selection; you propose, the human decides.
   - For a milestone case, group the list by epic; items without an epic form their own group. The choices are: all unchanged, all to one named milestone, or split up. The human names the milestone as free text, and the question lists the unreleased names. The selection holds the three choices.
   - For an epic case, group the items by the epic you propose and ask one question per group. The choices are: all to the proposed epic, all unchanged, or split up. Items you have no proposal for form their own group, and its choices are: all to one named epic, all unchanged, or split up. The human names the epic as free text, and the question lists the open epics.
   - Splitting up goes per case. In an epic case, splitting a group goes item by item. In a milestone case, it continues by current epic, and goes item by item only when the human asks for it.
5. Carry out the answer with `ccpr item set <id> --parent <id>` or `ccpr item set <id> --milestone "<name>"`. A write that fails is reported to the human. Do not retry it. Go on with the next item. Right after each write, record in `verdicts.md` the item, the field, the previous value, the new value and the result; an answer that leaves the items unchanged is recorded too.
