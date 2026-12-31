"""Give Ollama’s Responses API a web search tool and ask for sources."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.ollama import OllamaResponses
    from agno.tools.duckduckgo import DuckDuckGoTools

    agent = Agent(
        model=OllamaResponses(
            id="gpt-oss:20b", host="http://localhost:11434", api_key=None
        ),
        tools=[DuckDuckGoTools()],
        instructions="""\
Search for recent reporting and cite the source of each claim.
If you cannot verify a development, leave it out.
""",
    )
    prompt = "What are two recent developments in open source AI?"

    agent.print_response(prompt, stream=args.stream)
