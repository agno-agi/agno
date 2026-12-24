"""Tell Super Agent what your company does and ask again in a new chat."""

from agno.db.sqlite import SqliteDb
from agno.goals import GoalsConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager

model = OpenAIResponses(id="gpt-6.1-terra")
agent_os = AgentOS(
    db=SqliteDb(db_file="tmp/company-details.db"),
    goals=GoalsConfig(name="Example company", model=model),
    manager=OSManager(model=model, access_docs=False),
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
