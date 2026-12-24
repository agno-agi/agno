"""Give AgentOS a standing responsibility for the documentation."""

from agno.db.sqlite import SqliteDb
from agno.goals import Goal
from agno.os import AgentOS

documentation = Goal(
    id="documentation",
    name="Documentation",
    objective="Keep the installation guide in sync with every release.",
)

agent_os = AgentOS(
    db=SqliteDb(db_file="tmp/first_goal.db"),
    goals=[documentation],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app)
