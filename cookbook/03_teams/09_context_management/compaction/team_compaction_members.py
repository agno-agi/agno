"""Give a researcher a smaller compaction threshold than the team leader."""

from uuid import uuid4

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    session_id = uuid4().hex
    db = SqliteDb(db_file="tmp/team_compactions.db")
    researcher = Agent(
        id="researcher",
        name="Researcher",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        role="Explain database indexes with a worked example in about 150 words.",
        add_history_to_context=True,
        num_history_runs=10,
        compaction=Compaction(compact_at_tokens=275, uncompacted_runs=1),
    )
    team = Team(
        name="Database Team",
        id="database-team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[researcher],
        db=db,
        add_history_to_context=True,
        instructions="""\
Delegate every question to the Researcher.
Answer in two sentences.
""",
        compaction=Compaction(compact_at_tokens=100_000),
    )

    for question in (
        "Explain a B-tree index with an example.",
        "How does a hash index work?",
        "Which of those indexes suits a range query?",
    ):
        result = team.run(question, session_id=session_id)
        result.raise_for_status()
        print(result.content)

    records = db.get_compactions_for_session(session_id)
    print("Compactions in this session:", len(records))
    for record in reversed(records):
        print(
            f"Owner {record['owner_id']} compacted {record['messages_compacted']} messages. "
            f"Tokens: {record['tokens_before']} -> {record['tokens_after']}"
        )
