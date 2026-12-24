"""Give Claude on Azure Foundry room to think through a scheduling problem."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.azure.claude import Claude

    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-6",
            max_tokens=2048,
            thinking={"type": "adaptive"},
        ),
    )
    agent.print_response(
        "A workshop ends at 3 pm. It includes three 35-minute sessions and "
        "a 10-minute break between sessions. When should it start? "
        "Show a timetable I can use to check the answer.",
        stream=args.stream,
    )
