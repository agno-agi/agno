"""Ask GPT-5.6 Sol to analyze a trolley problem."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-5.6-sol"),
    )
    agent.print_response(
        "A runaway trolley will hit five people unless you divert it onto a track with "
        "one person. Draw the two choices in ASCII, then compare the utilitarian and "
        "duty-based arguments.",
        stream=True,
    )
