"""Compare a user-supplied city with an optional public IP lookup."""

import argparse

from agno.agent import Agent

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lookup",
        action="store_true",
        help="Send the host's public IP to a location service over HTTP.",
    )
    args = parser.parse_args()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        add_location_to_context=args.lookup,
        instructions="""The visitor is in {city}.
Report the visitor's city separately from the server's approximate location.
If the server location is missing, say it is unknown.""",
    )
    agent.print_response(
        "Where are the visitor and the server?",
        dependencies={"city": "Lisbon"},
    )
