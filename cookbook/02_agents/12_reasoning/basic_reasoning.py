"""Ask for a checked answer to a price puzzle using native reasoning."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort="medium"),
    )
    reply = agent.run(
        "A bat and a ball cost $1.10 together. The bat costs $1 more than the ball. "
        "Give both prices in cents and verify the total and difference."
    )
    reply.raise_for_status()
    print(reply.content)
