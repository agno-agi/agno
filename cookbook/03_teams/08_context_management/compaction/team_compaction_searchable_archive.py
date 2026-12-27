"""Find one inventory row in the team leader's searchable archive."""

from uuid import uuid4

from agno.agent import Agent
from agno.compaction import Compaction, CompactionStatus
from agno.db.sqlite import SqliteDb
from agno.team import Team

PARTS = "\n".join(
    f"PART-{1000 + i}: bin {chr(65 + i % 6)}{i:02d}, {37 + i * 3} in stock, unit price {4.25 + i * 0.5:.2f}"
    for i in range(30)
)

if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    session_id = uuid4().hex
    team = Team(
        name="Parts Desk",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[
            Agent(
                name="Pricing Analyst",
                role="Calculate order totals.",
                model="openai:gpt-6.1-terra",
            )
        ],
        db=SqliteDb(db_file="tmp/team_compactions.db"),
        add_history_to_context=True,
        compaction=Compaction(
            compact_at_tokens=None,
            uncompacted_runs=1,
            compacted_token_budget=150,
            store_compacted_messages=True,
            search_compacted_messages=True,
        ),
    )

    for prompt in (
        f"Keep this parts list for later. Just acknowledge receipt.\n\n{PARTS}",
        "I'll ask about one item next. Tell me what identifier you need.",
    ):
        response = team.run(prompt, session_id=session_id)
        response.raise_for_status()
        print(response.content)

    result = team.compact(session_id=session_id)
    print(result.status.value, result.message)
    if result.status == CompactionStatus.SUMMARY_FAILED:
        raise RuntimeError(result.message)

    if result.record and result.record.archived:
        answer = team.run(
            "Search the compacted history for PART-1017. Which bin is it in and how many are in stock?",
            session_id=session_id,
        )
        answer.raise_for_status()
        for tool in answer.tools or []:
            if tool.tool_name == "search_compacted_history":
                print("Archive search:", tool.tool_args)
                break
        else:
            print("The leader answered without searching the archive.")
        print(answer.content)
    else:
        print("No archive was created. Skipping the lookup.")
