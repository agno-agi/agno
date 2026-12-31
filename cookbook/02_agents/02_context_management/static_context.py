"""Give an agent a fixed description of the current database."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

agent = Agent(
    model=OpenAIResponses(id="gpt-6.1-terra", store=False),
    instructions="Explain the impact of the proposed change in one sentence.",
    context="The app is running locally against a disposable SQLite database.",
)

if __name__ == "__main__":
    agent.print_response("Which database would dropping the orders table affect?")
