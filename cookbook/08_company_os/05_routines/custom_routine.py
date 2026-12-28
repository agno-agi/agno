"""Review release notes on demand and propose documentation fixes."""

from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.goals import Goal, Routine, Source
from agno.os import AgentOS
from agno.tools.company import CompanyTools

db = SqliteDb(db_file="tmp/release_review.db")
reviewer = Agent(
    id="reviewer",
    name="Release reviewer",
    model="openai:gpt-6.1-terra",
    db=db,
    tools=[CompanyTools(db)],
)

notes = Path(__file__).with_name("release_notes.md").resolve()
review = Routine(
    name="review-release",
    executor_type="agent",
    executor_id=reviewer.id,
    skills=["scan-sources", "propose-task"],
    instructions="""\
Read the release notes and find changes that affect installation.
Propose a task only if the installation guide needs an update.
Include the old and new requirements in the task.
""",
    auto_accept=False,
)
documentation = Goal(
    id="documentation",
    name="Documentation",
    objective="Keep the installation guide in sync with every release.",
    sources=[Source(id="releases", type="markdown", reference=str(notes))],
    routines=[review],
)

agent_os = AgentOS(
    db=db,
    agents=[reviewer],
    goals=[documentation],
    scheduler=True,
    scheduler_base_url=f"http://127.0.0.1:{getenv('AGENT_OS_PORT', '7777')}",
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
