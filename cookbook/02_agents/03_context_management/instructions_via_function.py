"""Use the agent's name when constructing its instructions."""

from agno.agent import Agent


def get_instructions(agent: Agent) -> str:
    return f"""Introduce yourself as {agent.name}.
Answer in a single haiku."""


agent = Agent(
    name="Willow",
    model="openai:gpt-6.1-terra",
    instructions=get_instructions,
)

if __name__ == "__main__":
    agent.print_response("Who are you?", stream=True)
