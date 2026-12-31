"""Ask Ollama’s Responses API for a two-sentence story."""

import asyncio
from argparse import ArgumentParser
from os import getenv

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    server = parser.add_mutually_exclusive_group()
    server.add_argument(
        "--host", help="Use a trusted Ollama server without cloud credentials."
    )
    server.add_argument(
        "--cloud",
        action="store_true",
        help="Send this request to Ollama Cloud. Charges may apply.",
    )
    args = parser.parse_args()
    if args.cloud and not getenv("OLLAMA_API_KEY"):
        raise SystemExit("Set OLLAMA_API_KEY for Ollama Cloud.")

    from agno.agent import Agent
    from agno.models.ollama import OllamaResponses

    if args.cloud:
        model = OllamaResponses(id="gpt-oss:20b", host="https://ollama.com")
    else:
        model = OllamaResponses(
            id="gpt-oss:20b", host=args.host or "http://localhost:11434", api_key=None
        )

    agent = Agent(model=model)
    prompt = "Write a two-sentence mystery set in a greenhouse."

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
