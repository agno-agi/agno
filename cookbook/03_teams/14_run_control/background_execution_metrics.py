"""Read leader, member and session usage after a background team run."""

import asyncio

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.team import Team


def sample_price(symbol: str) -> str:
    """Return a fictional price for the demo ticker."""
    return "DEMO: $42.00" if symbol.upper() == "DEMO" else "Unknown symbol"


async def main() -> None:
    analyst = Agent(
        name="Analyst",
        role="Use sample_price to retrieve the fictional quote.",
        model="openai:gpt-6.1-terra",
        tools=[sample_price],
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[analyst],
        instructions="Ask Analyst for the quote. Label it as sample data.",
        db=InMemoryDb(),
        store_member_responses=True,
    )
    run = await team.arun("What is the sample price for DEMO?", background=True)
    if run.status == RunStatus.error:
        run.raise_for_status()
    if not run.run_id:
        raise RuntimeError("The team did not return a run ID.")
    print(run.run_id, run.status.value)

    for _ in range(60):
        await asyncio.sleep(1)
        result = await team.aget_run_output(
            run_id=run.run_id, session_id=run.session_id
        )
        if not result or result.status in (RunStatus.pending, RunStatus.running):
            continue
        if not isinstance(result, TeamRunOutput):
            raise RuntimeError("Expected the leader's team run.")
        print(result.status.value)
        result.raise_for_status()
        if result.status != RunStatus.completed:
            return
        print(result.content)
        if result.metrics:
            print(
                "Leader tokens:",
                result.metrics.total_tokens,
                "seconds:",
                result.metrics.duration,
            )
            for role, models in (result.metrics.details or {}).items():
                for model in models:
                    print(role, model.id, model.total_tokens)
        for member in result.member_responses or []:
            member.raise_for_status()
            if member.metrics:
                print("Member tokens:", member.metrics.total_tokens)
        session = await team.aget_session_metrics(session_id=run.session_id)
        if session:
            print("Session tokens:", session.total_tokens)
        return

    raise TimeoutError("The team did not finish within 60 polls.")


if __name__ == "__main__":
    asyncio.run(main())
