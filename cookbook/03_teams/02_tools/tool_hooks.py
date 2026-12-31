"""Time a team's delegation and the lookup performed by its member."""

from inspect import isgenerator
from time import perf_counter
from typing import Any, Callable

from agno.agent import Agent
from agno.team import Team


def time_tool(function_name: str, function_call: Callable, arguments: dict[str, Any]):
    started = perf_counter()

    def report():
        print(f"{function_name} took {perf_counter() - started:.3f} seconds")

    try:
        result = function_call(**arguments)
    except BaseException:
        report()
        raise

    if isgenerator(result):
        # Delegation finishes when its stream is consumed.
        def timed_stream():
            try:
                return (yield from result)
            finally:
                report()

        return timed_stream()

    report()
    return result


def stock(item: str) -> int:
    """Count the units of an item in stock."""
    return {"desk": 4, "chair": 12}.get(item.lower(), 0)


if __name__ == "__main__":
    clerk = Agent(
        id="clerk",
        name="Stock clerk",
        role="Look up inventory.",
        model="openai:gpt-6.1-terra",
        tools=[stock],
        tool_hooks=[time_tool],
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[clerk],
        tool_hooks=[time_tool],
        instructions="""\
Ask the clerk to check stock before promising an item.
If stock falls short, give the number of missing units.
""",
    )
    team.print_response("Can we supply six desks today?", stream=True)
