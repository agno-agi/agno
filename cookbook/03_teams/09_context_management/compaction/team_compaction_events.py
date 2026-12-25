"""Watch a team compact older turns during an asynchronous stream."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent as MemberError
from agno.run.team import (
    CompactionCompletedEvent,
    CompactionStartedEvent,
    RunCompletedEvent,
    RunErrorEvent,
    RunStartedEvent,
)
from agno.team import Team


async def main() -> None:
    from agno.models.openai import OpenAIResponses

    session_id = uuid4().hex
    team = Team(
        name="Messaging Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[
            Agent(
                id="explainer",
                name="Explainer",
                model="openai:gpt-6.1-terra",
                role="Explain messaging concepts with a worked example in about 150 words.",
            )
        ],
        db=SqliteDb(db_file="tmp/team_compactions.db"),
        add_history_to_context=True,
        instructions="Delegate each question to the Explainer and include its example in your answer.",
        # A low threshold lets a short example trigger compaction.
        compaction=Compaction(compact_at_tokens=1_250, uncompacted_runs=1),
    )

    completed = 0
    for question in (
        "What is a message queue?",
        "How does a topic differ from a queue?",
        "Which should I use if two services must each receive every update?",
    ):
        print(question)
        async for event in team.arun(
            question, session_id=session_id, stream=True, stream_events=True
        ):
            if isinstance(event, (RunErrorEvent, MemberError)):
                raise RuntimeError(str(event.content))
            elif isinstance(event, (RunStartedEvent, CompactionStartedEvent)):
                print(event.event)
            elif isinstance(event, CompactionCompletedEvent):
                completed += 1
                print(event.event, f"Replaced {event.messages_compacted} messages")
                print(
                    f"Tokens: {event.tokens_before} -> {event.tokens_after}, archived={event.archived}"
                )
            elif isinstance(event, RunCompletedEvent):
                print(event.event, event.content)

    print("Completed compactions:", completed)


if __name__ == "__main__":
    asyncio.run(main())
