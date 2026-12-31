"""Compare two choices using native reasoning on the Responses API."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--stream", action="store_true", help="Stream the response.")
    args = parser.parse_args()

    agent = Agent(
        model=OpenAIResponses(
            id="gpt-6.1-terra", reasoning_effort="medium", reasoning_summary="auto"
        )
    )
    agent.print_response(
        "A runaway trolley will hit five people unless it switches to a track with "
        "one person. Sketch both routes in ASCII. Compare the two choices from "
        "utilitarian and duty-based perspectives.",
        stream=args.stream,
        show_full_reasoning=True,
    )
