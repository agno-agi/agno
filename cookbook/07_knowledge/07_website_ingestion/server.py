"""Serve the Knowledge Agent and give Super Agent access to ingestion."""

from agno.os import AgentOS, OSManager
from knowledge import db, knowledge
from knowledge_agent import knowledge_agent

model = "openai:gpt-6.1-terra"

agent_os = AgentOS(
    db=db,
    tracing=True,
    name="My Agent Platform",
    agents=[knowledge_agent],
    knowledge=[knowledge],
    manager=OSManager(model=model, manage_knowledge=True),
)

app = agent_os.get_app()
