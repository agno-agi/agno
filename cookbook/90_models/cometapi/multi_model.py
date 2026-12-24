"""Compare two models on the same prompt through CometAPI."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("first", help="A model ID available to your CometAPI account.")
    parser.add_argument("second", help="A different model ID for comparison.")
    args = parser.parse_args()
    if args.first == args.second:
        parser.error("Choose two different models.")

    from agno.agent import Agent
    from agno.models.cometapi import CometAPI

    prompt = (
        "Explain why the sky looks blue to a six-year-old. Use at most two sentences."
    )
    first = Agent(model=CometAPI(id=args.first))
    second = Agent(model=CometAPI(id=args.second))
    for agent, model_id in ((first, args.first), (second, args.second)):
        print(model_id)
        answer = agent.run(prompt)
        answer.raise_for_status()
        print(answer.content)
