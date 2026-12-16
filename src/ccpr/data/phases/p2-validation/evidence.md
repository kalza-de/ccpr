---
id: evidence
agent: orchestrator
inputs:
  - .ccpr-docs/project/validation.md
outputs:
  - .ccpr-docs/project/validation.md
---
Add only the `## Evidence` section; keep the others untouched.
Collect evidence for the user, market and business assumptions. Performed
by the orchestrator directly; subagents cannot talk to the human or search
the web.

1. Go through those assumptions in `.ccpr-docs/project/validation.md`. For each,
   ask the human what evidence exists: users asked, numbers, existing usage.
   Optionally search the web for market data.
2. Add an `## Evidence` section. Per assumption, list each piece of
   evidence with its source (who said it and when, which document, which
   URL). Before you write the section, replace each secret value and each piece of personal data in the evidence and its sources by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.
3. A claim without a source is an opinion: write it down, labelled as
   `Opinion`. Never turn an opinion into evidence and never invent a source.
4. If the human has no evidence for an assumption, the `## Evidence`
   section says so for that assumption: "no evidence from the target group,
   per the human, <date>". Never leave it silent.
5. Mark this step done with `ccpr step done evidence` only after the human
   answered the questions of step 1.
