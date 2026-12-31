"""Compare DeepSeek V4 Pro reasoning effort on a river-crossing puzzle."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--effort", choices=["high", "max"], default="max")
    args = parser.parse_args()

    from agno.models.deepseek import DeepSeek

    agent = Agent(model=DeepSeek(id="deepseek-v4-pro", reasoning_effort=args.effort))
    task = """\
A farmer must cross a river with a fox, a chicken and a sack of grain.
The boat holds the farmer and one item. The farmer can also travel alone.
The fox cannot be left alone with the chicken, or the chicken with the grain.
List each crossing in order, including the return trips.
"""
    agent.print_response(task, stream=True, show_full_reasoning=True)
