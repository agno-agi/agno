"""Reject an answer shorter than twenty characters before showing it."""

from agno.agent import Agent
from agno.exceptions import CheckTrigger, OutputCheckError
from agno.run.agent import RunOutput


def enforce_non_empty_output(run_output: RunOutput) -> None:
    """Reject empty or very short responses."""
    content = (run_output.content or "").strip()
    if len(content) < 20:
        raise OutputCheckError(
            "Output is too short to be useful.",
            check_trigger=CheckTrigger.OUTPUT_NOT_ALLOWED,
        )


agent = Agent(
    name="Output-Checked Agent",
    model="openai:gpt-6.1-terra",
    post_hooks=[enforce_non_empty_output],
)

if __name__ == "__main__":
    result = agent.run("Summarize the key ideas in clean architecture.")
    result.raise_for_status()
    print(result.content)
