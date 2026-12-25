"""See how Agno sends seven Python return types back to a model."""

import asyncio
from argparse import ArgumentParser
from dataclasses import dataclass

from agno.agent import Agent
from pydantic import BaseModel


class Guest(BaseModel):
    name: str
    city: str


@dataclass
class Badge:
    name: str
    city: str


def guest_details(name: str, city: str) -> dict[str, str]:
    """Return the guest details as a dictionary."""
    return {"name": name, "city": city}


def guest_list(names: list[str]) -> list[str]:
    """Keep all guest names in order."""
    return names


def unique_names(names: list[str]) -> set[str]:
    """Remove duplicate guest names."""
    return set(names)


def seating_pair(name: str, city: str) -> tuple[str, str]:
    """Return a guest and city as a tuple."""
    return name, city


def welcome(names: list[str]):
    """Generate one greeting per guest."""
    for name in names:
        yield f"Welcome, {name}! "


async def welcome_async(names: list[str]):
    """Generate one greeting per guest asynchronously."""
    for greeting in welcome(names):
        yield greeting


def guest_record(name: str, city: str) -> Guest:
    """Validate a guest as a Pydantic model."""
    return Guest(name=name, city=city)


def guest_badge(name: str, city: str) -> Badge:
    """Create a guest badge as a dataclass."""
    return Badge(name=name, city=city)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            guest_details,
            guest_list,
            unique_names,
            seating_pair,
            welcome_async if args.use_async else welcome,
            guest_record,
            guest_badge,
        ],
        instructions="""\
Call each tool once. Use the first guest for tools that take one name and city.
Compare which results preserve duplicates and which keep the field names.
""",
    )
    prompt = "Check the guest list for Ada from London, Sam from Leeds and Ada from London again."
    result = asyncio.run(agent.arun(prompt)) if args.use_async else agent.run(prompt)
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the guest tools.")
    for call in result.tools:
        print(call.tool_name, call.result)
    print(result.content)
