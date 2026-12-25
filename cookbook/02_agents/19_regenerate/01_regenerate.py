"""Compare replacing a draft with keeping both versions of it."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.session.agent import AgentSession


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        checkpoint="tool-batch",
    )
    session_id = "invitations"
    first = await agent.arun(
        "Invite our book club to a picnic on Saturday.", session_id=session_id
    )
    first.raise_for_status()

    # By default the next draft takes the original's place in conversation history.
    second = await agent.acontinue_run(
        run_id=first.run_id,
        session_id=session_id,
        regenerate=True,
        additional_instructions="Keep the invitation under 30 words.",
    )
    second.raise_for_status()

    # Start from the latest draft and keep it visible alongside the alternative.
    third = await agent.acontinue_run(
        run_id=second.run_id,
        session_id=session_id,
        regenerate=True,
        replace_original=False,
        additional_instructions="Try a rhyming invitation.",
    )
    third.raise_for_status()

    session = await agent.aget_session(session_id=session_id)
    if not isinstance(session, AgentSession):
        raise RuntimeError("The invitation session was not saved.")
    for run in session.runs or []:
        print(run.status.value, run.run_id)
        print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
