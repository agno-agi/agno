"""Recommend books with GPT-OSS on Hugging Face through LiteLLM."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.litellm import LiteLLM

    agent = Agent(
        model=LiteLLM(id="huggingface/openai/gpt-oss-120b", top_p=0.95),
    )
    question = (
        "Recommend two books about the meaning of life. Give one reason for each."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
