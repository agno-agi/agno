"""Use high reasoning effort to find a meeting slot that satisfies three constraints."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort="high"))
    reply = agent.run(
        "A 30-minute meeting must start on the hour or half hour. "
        "Ada can meet between 9 and 11. Sam is free from 10 to noon. "
        "Lee needs to leave at 10:45. Which times work? Explain your answer."
    )
    reply.raise_for_status()
    print(reply.content)
