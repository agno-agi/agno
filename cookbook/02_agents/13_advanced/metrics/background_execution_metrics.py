"""Read the saved usage of a background agent after it reports a sample price."""

import asyncio

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.base import RunStatus


def sample_price(symbol: str) -> str:
    """Look up a fictional quote for the demo."""
    return "DEMO: $42.00" if symbol.upper() == "DEMO" else "Unknown symbol"


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[sample_price],
        db=InMemoryDb(),
    )
    run = await agent.arun(
        "Use sample_price to get a fictional quote for DEMO.", background=True
    )
    if run.status == RunStatus.error:
        run.raise_for_status()
    if not run.run_id:
        raise RuntimeError("No background run ID returned.")
    print(run.run_id, run.status.value)

    for _ in range(60):
        await asyncio.sleep(1)
        saved = await agent.aget_run_output(
            run_id=run.run_id, session_id=run.session_id
        )
        if not saved or saved.status in (RunStatus.pending, RunStatus.running):
            continue
        print(saved.status.value)
        saved.raise_for_status()
        print(saved.content)
        if saved.metrics:
            print("Run tokens:", saved.metrics.total_tokens)
            print("Seconds to first response:", saved.metrics.time_to_first_token)
            print("Duration in seconds:", saved.metrics.duration)
            for role, models in (saved.metrics.details or {}).items():
                for model in models:
                    print(role, model.id, model.total_tokens)
        session = await agent.aget_session_metrics(session_id=run.session_id)
        if session:
            print("Session tokens:", session.total_tokens)
        return

    raise TimeoutError("The agent did not finish within 60 polls.")


if __name__ == "__main__":
    asyncio.run(main())
