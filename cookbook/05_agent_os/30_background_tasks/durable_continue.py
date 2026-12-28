"""Pause a background run for approval, then resume the same job.

Use a dedicated development database. The worker can claim existing jobs.
See README.md for the submit, inspect and confirm requests.
"""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, QueueConfig
from agno.tools import tool


@tool(requires_confirmation=True)
def delete_temp_files(directory: str) -> str:
    """Simulate deleting temporary files after confirmation."""
    return f"Simulation only. No files changed in {directory}."


db = PostgresDb(
    db_url=getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
)
agent = Agent(
    name="HITL Agent",
    id="hitl-agent",
    model="openai:gpt-6.1-terra",
    db=db,
    tools=[delete_temp_files],
    instructions="""\
Use delete_temp_files when asked to clean up a directory.
Make clear that this is a simulation and no files change.
""",
)

agent_os = AgentOS(agents=[agent], db=db, queue=QueueConfig(durable=True))
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
