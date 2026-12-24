"""Ask GPT-OSS through Hugging Face for two book recommendations."""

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

    from agno.models.huggingface import HuggingFace

    agent = Agent(
        model=HuggingFace(id="openai/gpt-oss-120b", max_tokens=4096, temperature=0)
    )
    question = (
        "Recommend two books about the meaning of life. Give one reason for each."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
