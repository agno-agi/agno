"""Choose how much detail an agent puts into a release note."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verbosity", choices=["low", "medium", "high"], default="high"
    )
    level = parser.parse_args().verbosity

    agent = Agent(model=OpenAIResponses(id="gpt-6.1-terra", verbosity=level))
    reply = agent.run(
        "Write a release note for a calendar app. People can now undo a deleted meeting "
        "for 30 seconds. Restoring it also restores its guest list and reminders."
    )
    reply.raise_for_status()
    print("Verbosity", level)
    print(reply.content)
