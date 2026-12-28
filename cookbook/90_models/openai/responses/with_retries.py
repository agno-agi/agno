"""Retry transient OpenAI Responses errors with exponential backoff.

This sends a real request. A successful first attempt returns immediately.
On repeated temporary failures, Agno waits one, two and four seconds.
"""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id="gpt-6.1-terra",
            # Keep the retry budget in Agno instead of stacking SDK retries.
            max_retries=0,
            retries=3,
            delay_between_retries=1,
            exponential_backoff=True,
        ),
    )

    reply = agent.run("What is the capital of France?")
    reply.raise_for_status()
    print(reply.content)
