"""Turn three travel notes into typed city cards in parallel."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus
from pydantic import BaseModel


class CityCard(BaseModel):
    city: str
    country: str
    landmark: str
    travel_tip: str


async def main(folder: str) -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file=str(Path(folder) / "cards.db")),
        instructions="""\
Extract one city card from each travel note.
Keep the landmark's original name and use only the supplied tip.
""",
    )
    notes = [
        "Tokyo, Japan. Visit Tokyo Tower at sunset.",
        "Paris, France. Walk to the Eiffel Tower from Trocadéro.",
        "New York, USA. Bring a picnic to Central Park.",
    ]

    # Give each run an independent conversation on the same agent.
    pending = {}
    for note in notes:
        run = await agent.arun(
            note, background=True, session_id=str(uuid4()), output_schema=CityCard
        )
        if not run.run_id:
            raise RuntimeError("The background run returned no ID.")
        pending[run.run_id] = run.session_id
        print(run.run_id, run.status.value)

    failures = []
    for _ in range(60):
        await asyncio.sleep(0.5)
        for run_id, session_id in list(pending.items()):
            result = await agent.aget_run_output(run_id=run_id, session_id=session_id)
            if result is None or result.status in (
                RunStatus.pending,
                RunStatus.running,
            ):
                continue
            del pending[run_id]
            if result.status != RunStatus.completed:
                failures.append(
                    f"Run {run_id} ended with {result.status.value}: {result.content}"
                )
                continue

            # Storage can return a JSON string or a dictionary.
            content = result.content
            card = (
                CityCard.model_validate_json(content)
                if isinstance(content, str)
                else CityCard.model_validate(content)
            )
            print(f"{card.city}, {card.country} — {card.landmark}: {card.travel_tip}")
        if not pending:
            break

    if pending:
        for run_id in pending:
            await agent.acancel_run(run_id)
        failures.append(
            f"Polling timed out. Requested cancellation of {len(pending)} unfinished runs."
        )
    if failures:
        raise RuntimeError("\n".join(failures))


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        asyncio.run(main(folder))
