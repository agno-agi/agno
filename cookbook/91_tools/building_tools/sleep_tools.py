"""Pause for two or five seconds directly or through an agent."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent
from agno.tools.sleep import SleepTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, choices=[2, 5], default=2)
    parser.add_argument(
        "--agent", action="store_true", help="Ask OpenAI to start the pause."
    )
    args = parser.parse_args()
    timer = SleepTools(enable_sleep=True)

    if not args.agent:
        print(timer.sleep(args.seconds))
    else:
        if not getenv("OPENAI_API_KEY"):
            parser.error("Set OPENAI_API_KEY to use --agent.")

        def pause() -> str:
            """Wait for the interval selected by the reader."""
            return timer.sleep(args.seconds)

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[pause],
            tool_call_limit=1,
            instructions="Call pause once and report how long the timer waited.",
        )
        result = agent.run("Start my timer.")
        result.raise_for_status()
        if not result.tools or result.tools[0].tool_call_error:
            raise RuntimeError("The timer did not finish.")
        print(result.content)
