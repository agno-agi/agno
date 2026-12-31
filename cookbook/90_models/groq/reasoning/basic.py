"""Choose a reasoning effort for a scheduling puzzle on Groq."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--effort", choices=("low", "medium", "high"), default="medium")
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.groq import Groq

    agent = Agent(
        model=Groq(
            id="openai/gpt-oss-120b", request_params={"reasoning_effort": args.effort}
        )
    )
    prompt = (
        "A workshop starts at 09:10 and has three 35-minute sessions with a "
        "10-minute break between sessions. Can it finish by 11:10? "
        "Give the finish time and explain the calculation."
    )
    if args.stream:
        agent.print_response(prompt, stream=True)
    else:
        result = agent.run(prompt)
        result.raise_for_status()
        print(result.content)
