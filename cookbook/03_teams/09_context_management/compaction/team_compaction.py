"""Summarize the leader's older turns and compare the stored chat before and after."""

from uuid import uuid4

from agno.agent import Agent
from agno.compaction import Compaction, CompactionStatus
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    session_id = uuid4().hex
    team = Team(
        name="Travel Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[
            Agent(
                name="Trip Planner",
                model="openai:gpt-6.1-terra",
                role="Plan routes between cities.",
            ),
            Agent(
                name="Budget Analyst",
                model="openai:gpt-6.1-terra",
                role="Divide a budget across travel days.",
            ),
        ],
        db=SqliteDb(db_file="tmp/team_compactions.db"),
        add_history_to_context=True,
        compaction=Compaction(compact_at_tokens=None, uncompacted_runs=1),
    )

    for message in (
        "I have 4000 dollars for a week in Japan in April. Divide it into three spending categories.",
        "Suggest two cities for a week-long trip. Answer in one sentence.",
    ):
        reply = team.run(message, session_id=session_id)
        reply.raise_for_status()
        print(reply.content)

    before = team.get_chat_history(session_id=session_id)
    result = team.compact(session_id=session_id)
    print(result.status.value, result.message)
    if result.status == CompactionStatus.SUMMARY_FAILED:
        raise RuntimeError(result.message)

    after = team.get_chat_history(session_id=session_id)
    print(f"Saved chat messages before and after: {len(before)} and {len(after)}")
    if result.record:
        record = result.record
        print(f"Estimated tokens: {record.tokens_before} -> {record.tokens_after}")
        reminder = team.run("What budget did I set?", session_id=session_id)
        reminder.raise_for_status()
        print(reminder.content)
