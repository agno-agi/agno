"""Persist background jobs in Postgres and inspect their status after a restart.

Use a dedicated development DATABASE_URL and OPENAI_API_KEY.
Run: .venvs/demo/bin/python cookbook/05_agent_os/30_background_tasks/durable_queue.py
Try: submit a background run as shown in README.md and inspect /queue/stats.
"""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, QueueConfig

db = PostgresDb(
    db_url=getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
)

agent = Agent(
    name="Durable Agent",
    id="durable-agent",
    model="openai:gpt-6.1-terra",
    description="An agent whose background runs survive crashes and deploys",
    db=db,
)

agent_os = AgentOS(
    description="AgentOS with a durable job queue",
    agents=[agent],
    db=db,
    queue=QueueConfig(
        durable=True,  # queue table lives in the Postgres above
        max_concurrency=8,  # per replica
        max_queue_depth=1000,  # global bound -> 429 beyond it
        # A crashed attempt can already have performed external work.
        # Retrying it automatically could repeat those effects.
        max_attempts=1,
    ),
)
app = agent_os.get_app()


if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
