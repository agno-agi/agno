"""Set Claude's network timeout in seconds and disable SDK retries.

Try --timeout 1 to see what happens when a request takes too long.
"""

from argparse import ArgumentParser
from math import isfinite

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--timeout", type=float, default=15.0, help="Timeout in seconds"
    )
    args = parser.parse_args()
    if not isfinite(args.timeout) or args.timeout <= 0:
        parser.error("Use a positive timeout.")

    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-5-20250929",
            timeout=args.timeout,
            client_params={"max_retries": 0},
        )
    )
    response = agent.run("Tell a two-sentence mystery set on a train.")
    response.raise_for_status()
    print(response.content)
