"""Find a recent Python release with a Qwen model served by vLLM and web search."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.vllm import VLLM
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the full response."
    )
    args = parser.parse_args()

    agent = Agent(
        model=VLLM(id="Qwen/Qwen2.5-7B-Instruct", top_k=20, enable_thinking=False),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search python.org for a recent stable Python release.
Report the version, date and announcement URL. Say if the results lack a date.
""",
    )
    question = "Which recent Python release did you find?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=not args.no_stream))
    else:
        agent.print_response(question, stream=not args.no_stream)
