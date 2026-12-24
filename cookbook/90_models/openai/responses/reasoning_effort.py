"""Use high reasoning effort and request a summary for a light switch puzzle."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id="gpt-5.5", reasoning_effort="xhigh", reasoning_summary="auto"
        )
    )

    agent.print_response(
        "Three switches downstairs, one bulb upstairs. One trip up. Which switch?",
        stream=True,
    )
