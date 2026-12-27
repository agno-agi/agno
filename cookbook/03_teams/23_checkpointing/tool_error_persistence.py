"""Read a saved team tool error, then continue a run after a model outage."""

import asyncio
from typing import NoReturn
from uuid import uuid4

from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.exceptions import ModelProviderError
from agno.models.openai import OpenAIResponses
from agno.run import RunStatus
from agno.team import Team


def check_departure(train: str) -> str:
    """Look up a train on a departure board that is offline today."""
    raise ValueError(f"The departure board is offline for {train}.")


class UnavailableModel(OpenAIResponses):
    """Simulate one provider outage locally without changing credentials."""

    def invoke(self, *args, **kwargs) -> NoReturn:
        raise ModelProviderError("Simulated model outage", status_code=503)

    async def ainvoke(self, *args, **kwargs) -> NoReturn:
        self.invoke(*args, **kwargs)


async def main() -> None:
    db = SqliteDb(db_file="tmp/team_departures.db")

    # A tool error becomes part of the conversation. The team can still answer.
    desk = Team(
        members=[],
        model="openai:gpt-6.1-terra",
        db=db,
        checkpoint="tool-batch",
        tools=[check_departure],
        instructions="""Call check_departure once for the requested train.
If the board is unavailable, explain how to check at the station.""",
    )
    reply = await desk.arun("When does train 204 leave?", session_id=uuid4().hex)
    reply.raise_for_status()
    print(reply.content)
    saved = db.get_run(run_id=reply.run_id)
    if not saved:
        raise RuntimeError("The departure inquiry was not saved.")
    errors = [m.content for m in saved.messages or [] if m.tool_call_error]
    if errors:
        print("Saved tool error:", errors[0])
    else:
        print(
            "No tool error was recorded. Check whether the model called check_departure."
        )

    # A provider outage stops a different run before it can answer.
    session_id = uuid4().hex
    offline = Team(
        members=[],
        name="Travel desk",
        model=UnavailableModel(id="gpt-6.1-terra"),
        db=db,
        checkpoint="tool-batch",
        retries=0,
    )
    failed = await offline.arun(
        "Where can I find the platform number?", session_id=session_id
    )
    interrupted = db.get_run(run_id=failed.run_id)
    if not interrupted or interrupted.status != RunStatus.error:
        raise RuntimeError("Expected a saved run with a model error.")
    print("Interrupted run:", interrupted.run_id)
    question = next(
        (m.content for m in interrupted.messages or [] if m.role == "user"), None
    )
    if not question:
        raise RuntimeError("The saved run is missing the user's question.")
    print("Saved question:", question)

    # Reopen the run from SQLite. The user does not have to ask again.
    online = Team(
        members=[],
        name="Travel desk",
        model="openai:gpt-6.1-terra",
        db=db,
        checkpoint="tool-batch",
    )
    resumed = await online.acontinue_run(
        run_id=interrupted.run_id, session_id=session_id
    )
    resumed.raise_for_status()
    print("Resumed run:", resumed.run_id)
    print(resumed.content)
    session = db.get_session(session_id=session_id, session_type=SessionType.TEAM)
    if not session or not session.runs:
        raise RuntimeError("The resumed session has no saved runs.")
    print("Saved runs after recovery:", len(session.runs))
    print("Final status:", session.runs[-1].status.value)


if __name__ == "__main__":
    asyncio.run(main())
