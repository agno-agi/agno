"""Send a short story prompt using the OpenAI Flex service tier."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(model=OpenAIResponses(id="gpt-5.6-terra", service_tier="flex"))

    agent.print_response("Tell a two-sentence horror story.", stream=True)
