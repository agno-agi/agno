"""Give Gemini a thinking budget for a river crossing puzzle."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )

    args = parser.parse_args()

    agent = Agent(
        model=Gemini(id="gemini-2.5-pro", thinking_budget=1280, include_thoughts=True)
    )
    prompt = (
        "Three missionaries and three cannibals need to cross a river. "
        "A boat carries one or two people per trip. On either bank with "
        "missionaries, the cannibals must never outnumber them. "
        "Show a safe crossing in an ASCII diagram, one trip per row."
    )
    if args.stream:
        agent.print_response(prompt, stream=True)
    else:
        result = agent.run(prompt)
        result.raise_for_status()
        print(result.content)
        if result.metrics and result.metrics.reasoning_tokens is not None:
            print(f"Reasoning tokens: {result.metrics.reasoning_tokens}")
