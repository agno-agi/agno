"""
Static Context
==============

Give the agent facts about the current environment. Try asking which database
a migration would affect.
"""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna", store=False),
    instructions="Explain the impact of the proposed change in one sentence.",
    context="The app is running locally against a disposable SQLite database.",
)

# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response("Which database would dropping the orders table affect?")
