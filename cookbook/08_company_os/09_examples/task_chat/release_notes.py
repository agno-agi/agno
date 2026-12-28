"""Compare asking for a release draft now with approving a proposed task."""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.goals import GoalsConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager, QueueConfig
from agno.registry import Registry

db = PostgresDb(
    db_url=getenv("COMPANY_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
    db_schema="company_release_chat",
)
writer = Agent(
    id="release-writer",
    name="Release Writer",
    description="Drafts release notes from supplied changes.",
    model="openai:gpt-6.1-terra",
    db=db,
    instructions="""\
Group the supplied changes under Added, Changed and Fixed.
Write one line per change. Include only facts from the brief.
""",
)

model = OpenAIResponses(id="gpt-6.1-terra")
agent_os = AgentOS(
    id="release-chat",
    db=db,
    agents=[writer],
    registry=Registry(agents=[writer]),
    goals=GoalsConfig(model=model),
    manager=OSManager(model=model, access_docs=False),
    queue=QueueConfig(durable=True, db=db),
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
