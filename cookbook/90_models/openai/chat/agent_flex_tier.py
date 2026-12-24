"""Choose the service tier for one OpenAI Responses request."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=["flex", "default"], default="flex")
    tier = parser.parse_args().tier

    agent = Agent(model=OpenAIResponses(id="gpt-6.1-terra", service_tier=tier))
    print("Requested service tier", tier)
    reply = agent.run("Write a two-sentence mystery set in a closed library.")
    reply.raise_for_status()
    print(reply.content)
