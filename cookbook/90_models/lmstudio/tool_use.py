"""Give LM Studio a web search tool and ask for sources."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--model",
        default="qwen2.5-7b-instruct-1m",
        help="The model identifier shown in LM Studio.",
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.lmstudio import LMStudio
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=LMStudio(id=args.model),
        tools=[WebSearchTools()],
        instructions="""\
Search for recent reporting and cite the source of each claim.
If you cannot verify a development, leave it out.
""",
    )
    prompt = "What are two recent developments in rail travel in France?"

    agent.print_response(prompt, stream=args.stream)
