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
            retries=3,
            delay_between_retries=1,
            exponential_backoff=True,
        ),
    )

    agent.print_response("What is the capital of France?")
