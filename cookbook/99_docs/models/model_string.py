"""Choose a model by provider and ID without importing a provider class."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Answer in two sentences.",
)

if __name__ == "__main__":
    agent.print_response("Why is the sky blue?", stream=True)
