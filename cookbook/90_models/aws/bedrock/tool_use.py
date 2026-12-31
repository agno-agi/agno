"""Give the Bedrock Converse API a web search tool and ask for sources."""

import asyncio
from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.aws import AwsBedrock
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=AwsBedrock(id="us.anthropic.claude-haiku-4-5-20251001-v1:0"),
        tools=[WebSearchTools()],
        instructions="""\
Search for recent reporting and cite the source of each claim.
If you cannot verify a development, leave it out.
""",
    )
    prompt = "What are two recent developments in rail travel in France?"

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
