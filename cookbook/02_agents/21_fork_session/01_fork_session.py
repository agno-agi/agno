"""Copy a trip plan into a second session and explore two different routes."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.session.agent import AgentSession


async def main() -> None:
    agent = Agent(
        # Replay the history from each local session.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
    )
    user_id = "traveler"
    original = "weekend"
    plan = await agent.arun(
        "Suggest a Saturday morning in Kyoto for two cyclists.",
        session_id=original,
        user_id=user_id,
    )
    plan.raise_for_status()
    branch = await agent.afork_session(source_session_id=original, user_id=user_id)

    for session_id, question in (
        (branch, "Continue the afternoon in Osaka."),
        (original, "Stay in Kyoto for the afternoon."),
    ):
        answer = await agent.arun(question, session_id=session_id, user_id=user_id)
        answer.raise_for_status()
        session = await agent.aget_session(session_id=session_id, user_id=user_id)
        if not isinstance(session, AgentSession):
            raise RuntimeError("The travel session was not saved.")
        parent = (session.session_data or {}).get("forked_from_session_id")
        print("Session:", session_id, "Parent:", parent)
        for run in session.runs or []:
            print(run.run_id, run.content)


if __name__ == "__main__":
    asyncio.run(main())
