"""Ask GPT-4.1 to compare ethical arguments after a GPT-6.1 reasoning pass."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    # GPT-4.1 writes the answer. Only a native reasoning model can run the first pass.
    agent = Agent(
        model=OpenAIResponses(id="gpt-4.1"),
        reasoning_model=OpenAIResponses(
            id="gpt-6.1-terra", reasoning_effort="medium", reasoning_summary="auto"
        ),
    )
    agent.print_response(
        "A runaway trolley will hit five people unless you divert it onto a track with "
        "one person. Draw the two choices in ASCII, then compare the utilitarian and "
        "duty-based arguments.",
        stream=True,
    )
