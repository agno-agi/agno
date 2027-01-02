"""Serve two collections. Run uvicorn 08_multiple_knowledge_bases:app --port 7777."""

from agno.knowledge import Knowledge
from agno.os import AgentOS, OSManager
from agno.vectordb.lancedb import LanceDb
from knowledge import db, knowledge
from knowledge_agent import knowledge_agent

website = Knowledge(
    db=db,
    name="Website",
    vector_db=LanceDb(uri="tmp/lancedb", table_name="website"),
    allowed_hosts=["www.agno.com"],
)

agent_os = AgentOS(
    db=db,
    agents=[knowledge_agent],
    knowledge=[knowledge, website],
    manager=OSManager(model="openai:gpt-5.6-luna", manage_knowledge=True),
)
app = agent_os.get_app()
