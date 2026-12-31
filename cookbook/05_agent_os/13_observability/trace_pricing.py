"""Follow a unit price from a local tool call to the final quote."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def unit_price() -> int:
    """Return the price of one seat in US dollars."""
    return 25


def app() -> FastAPI:
    db = SqliteDb(id="pricing", db_file="tmp/pricing.db")
    agent = Agent(
        id="pricing",
        name="Pricing",
        model="openai:gpt-6.1-terra",
        tools=[unit_price],
        instructions="""\
Call unit_price for each quote.
Show the number of seats, price per seat and total in US dollars.
""",
        db=db,
    )
    return AgentOS(agents=[agent], db=db, tracing=True).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
