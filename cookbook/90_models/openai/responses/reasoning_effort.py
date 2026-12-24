"""Use extra-high reasoning effort and request a summary for a light switch puzzle."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id="gpt-5.5", reasoning_effort="xhigh", reasoning_summary="auto"
        )
    )

    agent.print_response(
        "There are three switches downstairs and an incandescent bulb upstairs. Only one switch is connected. "
        "The bulb starts off and cold. How can I identify the switch with one trip upstairs?",
        stream=True,
    )
