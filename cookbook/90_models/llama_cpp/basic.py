"""Write one two-sentence story with llama.cpp."""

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
        "--no-stream", action="store_true", help="Wait for the complete story."
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port between 1 and 65535.")

    from agno.models.llama_cpp import LlamaCpp

    agent = Agent(
        model=LlamaCpp(id=args.model, base_url=f"http://127.0.0.1:{args.port}/v1")
    )
    prompt = "Write a two-sentence ghost story set in a closed railway station."
    agent.print_response(prompt, stream=not args.no_stream)
