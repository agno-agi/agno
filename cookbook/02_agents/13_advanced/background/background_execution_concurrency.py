"""Submit five questions and let two background runs execute at a time."""

import asyncio

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.base import RunStatus
from agno.run.concurrency import set_background_max_concurrency


async def main() -> None:
    # The limit is shared by background runs on this event loop.
    set_background_max_concurrency(2)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        instructions="Reply with just the capital city.",
    )
    pending = {}
    last_status = {}
    for country in ("France", "Japan", "Brazil", "Kenya", "Canada"):
        run = await agent.arun(
            f"What is the capital of {country}?", session_id=country, background=True
        )
        if run.status == RunStatus.error:
            run.raise_for_status()
        if not run.run_id:
            raise RuntimeError("The background run returned no ID.")
        pending[country] = run.run_id
        last_status[country] = run.status
        print(country, run.status.value)

    for _ in range(120):
        await asyncio.sleep(0.5)
        for country, run_id in list(pending.items()):
            saved = await agent.aget_run_output(run_id=run_id, session_id=country)
            if saved is None:
                continue
            if saved.status != last_status[country]:
                print(country, saved.status.value)
                last_status[country] = saved.status
            if saved.status in (RunStatus.pending, RunStatus.running):
                continue
            saved.raise_for_status()
            print(country, saved.content)
            del pending[country]
        if not pending:
            return

    raise TimeoutError(f"Still waiting for {', '.join(pending)} after 120 polls.")


if __name__ == "__main__":
    asyncio.run(main())
