"""Let a tool read the model ID from the agent that called it."""

from agno.agent import Agent


def get_agent_model(agent: Agent) -> str:
    """Return the configured model ID."""
    if agent.model is None:
        return "No model configured."
    return agent.model.id


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[get_agent_model],
    tool_choice="required",
    tool_call_limit=1,
)

if __name__ == "__main__":
    agent.print_response("Use the tool to tell me your model ID.", stream=True)
