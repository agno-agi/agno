"""AgentOS that deletes archived Company records automatically.

Archived Goals, Projects, Tasks, Sources and Routines are kept until someone deletes
them. With delete_archived_after_days set, Company's hourly automation deletes them
for good once they have been archived longer than that.

    export OPENAI_API_KEY=...
    ./cookbook/scripts/run_pgvector.sh
    .venv/bin/python cookbook/05_agent_os/30_company/26_auto_delete_archived_os.py

Then connect the AgentOS UI to http://localhost:7777, archive a Goal, Project or Task
and switch the list to Archived. It stays there for 30 days, then it is deleted.
"""

from os import getenv

from agno.company import Goal
from agno.db.postgres import PostgresDb
from agno.goals import GoalsConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager

PORT = int(getenv("AGENT_OS_PORT", "7777"))

db = PostgresDb(
    db_url=getenv("COMPANY_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
    db_schema="company_auto_delete",
)
model = OpenAIResponses(id="gpt-6.1-sol")

# ---------------------------------------------------------------------------
# Goals, with automatic cleanup of archived records
# ---------------------------------------------------------------------------
goals = GoalsConfig(
    model=model,
    goals=[
        Goal(
            name="Documentation",
            objective="Keep docs current with released SDK behavior",
        ),
        Goal(
            name="Launch",
            objective="Ship the next release on time",
        ),
    ],
    # Leave this out to keep archived records until someone deletes them.
    delete_archived_after_days=30,
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------
agent_os = AgentOS(
    id="company-auto-delete",
    description="Company that deletes archived records after 30 days",
    db=db,
    goals=goals,
    manager=OSManager(model=model, access_docs=False),
    # The scheduler runs Company's hourly automation, which does the cleanup.
    scheduler=True,
    scheduler_base_url=f"http://127.0.0.1:{PORT}",
    telemetry=False,
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent_os.serve(app=app, port=PORT)
