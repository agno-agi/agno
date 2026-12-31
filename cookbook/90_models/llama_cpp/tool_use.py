"""Ask a local llama.cpp model to find recent news with a web search tool."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default="ggml-org/gpt-oss-20b-GGUF",
        help="Model ID served by llama.cpp.",
    )
    parser.add_argument(
        "--port", type=int, default=8080, help="Local llama-server port."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port between 1 and 65535.")

    from agno.models.llama_cpp import LlamaCpp
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=LlamaCpp(id=args.model, base_url=f"http://127.0.0.1:{args.port}/v1"),
        tools=[WebSearchTools()],
    )
    prompt = (
        "Search the web for two recent news stories from France and cite both sources."
    )
    if args.stream:
        agent.print_response(prompt, stream=True)
    else:
        result = agent.run(prompt)
        result.raise_for_status()
        print(result.content)
