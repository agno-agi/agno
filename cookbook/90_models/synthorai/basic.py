"""Ask Synthorai for a two-sentence story."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.synthorai import Synthorai

    agent = Agent(model=Synthorai(id="claude-opus-5"))
    prompt = "Write a two-sentence horror story set in a library."
    if args.stream:
        agent.print_response(prompt, stream=True)
    else:
        result = agent.run(prompt)
        result.raise_for_status()
        print(result.content)
