"""Use GPT-5 mini to compare two businesses without looking up live prices."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(model=OpenAIResponses(id="gpt-5-mini"))
    agent.print_response(
        "Compare how NVIDIA and Tesla earn revenue. Give one business risk for "
        "each and name the filing you would check. Leave out current prices.",
        stream=True,
    )
