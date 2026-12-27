"""Log and time a local lookup using two tool hooks."""

from time import perf_counter
from typing import Callable

from agno.agent import Agent


def room_capacity(room: str) -> str:
    """Look up seating capacity in a sample venue."""
    rooms = {"Oak": 18, "Maple": 40}
    return f"{room} seats {rooms[room]}." if room in rooms else "Unknown room."


def logging_hook(function_name: str, func: Callable, args: dict):
    """Log the argument names before forwarding the call."""
    print("Calling", function_name, "with", list(args))
    return func(**args)


def timing_hook(function_name: str, func: Callable, args: dict):
    """Time the call and pass its result back to the agent."""
    start = perf_counter()
    result = func(**args)
    print(f"{function_name} took {perf_counter() - start:.6f} seconds")
    return result


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[room_capacity],
    tool_hooks=[logging_hook, timing_hook],
)

if __name__ == "__main__":
    agent.print_response(
        "Look up the capacity of Maple. Can it seat 24 people?", stream=True
    )
