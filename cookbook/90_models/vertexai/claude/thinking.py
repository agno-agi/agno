"""Give Claude on Vertex AI a 1,024-token thinking budget."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.vertexai.claude import Claude

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()
    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-5@20250929",
            max_tokens=2048,
            thinking={"type": "enabled", "budget_tokens": 1024},
        )
    )
    prompt = "Write a two-sentence horror story set in a library."
    agent.print_response(prompt, stream=args.stream)
