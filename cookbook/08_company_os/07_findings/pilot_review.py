"""Find a way to start a pilot sooner by comparing two team updates."""

from os import getenv
from pathlib import Path

from agno.db.sqlite import SqliteDb
from agno.goals import Goal, GoalsConfig, Routine, Source
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS

updates = Path(__file__).resolve().parent
review = Routine(
    name="review-pilot",
    skills=["scan-sources", "report-finding"],
    instructions="""\
Read both updates and check existing Findings on this Goal.
If Engineering can unblock Northstar, report a Finding with both links.
Use the key northstar-sandbox and explain what still needs confirmation.
Skip discoveries that are already in the history, even if acknowledged.
""",
)
pilots = Goal(
    id="pilots",
    name="Customer pilots",
    objective="Help customers start testing sooner.",
    sources=[
        Source(id="sales", type="markdown", reference=str(updates / "sales.md")),
        Source(
            id="engineering", type="markdown", reference=str(updates / "engineering.md")
        ),
    ],
    routines=[review],
)

agent_os = AgentOS(
    db=SqliteDb(db_file="tmp/pilot-review.db"),
    goals=GoalsConfig(model=OpenAIResponses(id="gpt-6.1-terra"), goals=[pilots]),
    scheduler=True,
    scheduler_base_url=f"http://127.0.0.1:{getenv('AGENT_OS_PORT', '7777')}",
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
