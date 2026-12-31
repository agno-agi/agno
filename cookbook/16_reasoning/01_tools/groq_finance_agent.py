"""Use reasoning tools with Qwen or GPT-OSS on Groq to check market data."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.tools.reasoning import ReasoningTools
from agno.tools.websearch import WebSearchTools

instructions = """\
Use the tools to check each figure before drawing a conclusion.
Label the date and source of the data and flag missing values.
"""

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        choices=["qwen/qwen3.6-27b", "openai/gpt-oss-120b"],
        default="qwen/qwen3.6-27b",
    )
    args = parser.parse_args()

    from agno.models.groq import Groq

    agent = Agent(
        model=Groq(id=args.model),
        tools=[ReasoningTools(add_instructions=True), WebSearchTools()],
        instructions=instructions,
    )
    agent.print_response(
        "Compare NVDA and TSLA using dated sources. Show the figures in a table and "
        "flag any missing data.",
        stream=True,
    )
