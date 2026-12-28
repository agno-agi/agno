"""
Resume a Background Run from a Checkpoint
=========================================

Use a dedicated PostgreSQL queue and simulate an interrupted invoice run.
On the second attempt, the worker can resume from the last completed tool
batch. The interrupted batch can run again. Both tools here are simulations.

Prerequisites: OPENAI_API_KEY and a dedicated PostgreSQL DATABASE_URL
Run: .venvs/demo/bin/python cookbook/05_agent_os/30_background_tasks/resume_from_checkpoint.py
Try: Follow the checkpoint walkthrough in README.md using a disposable worker.
"""

import asyncio
from os import getenv, getpid

from agno.agent import Agent
from agno.os import AgentOS, QueueConfig
from fastapi import FastAPI


def create_invoice(customer: str) -> str:
    """Simulate creating an invoice and return its ID."""
    print(f"create_invoice ran for {customer}")
    return f"Demo invoice INV-1001 created for {customer}"


async def send_invoice(invoice_id: str) -> str:
    """Simulate a slow delivery without contacting a billing service."""
    print(f"send_invoice started for {invoice_id}")
    await asyncio.sleep(30)
    print(f"send_invoice finished for {invoice_id}")
    return f"Simulated delivery of {invoice_id}"


def app() -> FastAPI:
    from agno.db.postgres import PostgresDb

    db_url = getenv("DATABASE_URL")
    if not db_url:
        raise ValueError(
            "Set DATABASE_URL to a dedicated PostgreSQL database for this worker."
        )

    db = PostgresDb(db_url=db_url)

    agent = Agent(
        name="Billing Agent",
        id="billing-agent",
        model="openai:gpt-6.1-terra",
        instructions="""\
First call create_invoice with the customer name. Wait for its result.
Then call send_invoice with the returned invoice ID.
Summarize the simulated delivery in one sentence.
""",
        tools=[create_invoice, send_invoice],
        # Finish the first batch before starting the slower second one.
        checkpoint="tool-batch",
        db=db,
    )

    agent_os = AgentOS(
        description="AgentOS whose queue retries resume from the last checkpoint",
        agents=[agent],
        db=db,
        queue=QueueConfig(
            durable=True,
            # A second attempt for a run whose worker was lost
            max_attempts=2,
            # How long a silent worker keeps its run before another takes it over
            lock_grace_seconds=15,
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    print(f"Demo worker process ID: {getpid()}")
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
