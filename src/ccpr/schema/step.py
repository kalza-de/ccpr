"""Step file schema: one prompt-template step within a phase manifest.

The dataclass here only covers the frontmatter. The Markdown body
(the prompt template) is validated separately by the document-loading
pipeline, which also requires it to be non-empty.
"""

from dataclasses import dataclass

# Reserved `agent` value for a step the orchestrator (the main Claude
# Code session) performs itself: no subagent is launched, so no
# `src/ccpr/data/agents/orchestrator.md` exists. `ccpr.resolver` accepts it without an
# agent-existence check; it must never appear in a `team` list.
ORCHESTRATOR_AGENT = "orchestrator"


@dataclass
class Step:
    """One step's frontmatter. Body = the prompt template."""

    id: str  # step id, referenced by a phase manifest's steps list
    agent: str  # agent name this step is delegated to, or the reserved value "orchestrator" (see ORCHESTRATOR_AGENT)
    model: str | None = None  # model override for this step
    inputs: list[str] | None = None  # documents/artifacts this step expects to exist
    outputs: list[str] | None = None  # documents/artifacts this step produces
    constraints: list[str] | None = None  # rules the agent must follow while executing this step
    # The step may run without a human present, as one headless session per unit of
    # work (the sprint runner). Declared by the step, never by a recipe; only the
    # engine's validation and `ccpr next` look at it.
    unattended: bool = False

    def validate(self):
        if self.unattended and self.agent != ORCHESTRATOR_AGENT:
            return [f"unattended: only a step of the {ORCHESTRATOR_AGENT!r} can run unattended (one headless session)"]
        return []
