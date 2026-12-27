"""Review a draft before allowing a simulated publication."""

from agno.agent import Agent
from agno.tools import tool


@tool(requires_confirmation=True)
def publish_research_brief(title: str, summary: str) -> str:
    """Simulate publishing a reviewed brief. Nothing leaves the script."""
    return f"Simulated publication of '{title}' ({len(summary)} characters)."


human_in_the_loop_agent = Agent(
    name="Agent with Human in the Loop",
    model="openai:gpt-6.1-terra",
    tools=[publish_research_brief],
    instructions="""Draft the brief from the supplied facts.
Call publish_research_brief only if the user asks to publish.
Report whether the simulated publication went ahead. Respect a rejection.""",
)

if __name__ == "__main__":
    draft = human_in_the_loop_agent.run(
        "Publish a brief titled 'Pilot results'. In this sample, 24 of 30 analysts used the new dashboard."
    )
    if not draft.is_paused:
        draft.raise_for_status()
        raise SystemExit("No request to publish was received.")

    for requirement in draft.active_requirements:
        if not requirement.needs_confirmation or requirement.tool_execution is None:
            raise SystemExit("Expected a publication approval request.")
        print("Review this draft", requirement.tool_execution.tool_args)
        if input("Simulate publication? [y/N] ").strip().lower() == "y":
            requirement.confirm()
        else:
            requirement.reject()

    result = human_in_the_loop_agent.continue_run(run_response=draft)
    result.raise_for_status()
    print(result.content)
