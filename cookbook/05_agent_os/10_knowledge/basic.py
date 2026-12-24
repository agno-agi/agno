"""Share a local knowledge base between an agent and the search API."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.os import AgentOS
from agno.vectordb.chroma import ChromaDb
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(
        id="knowledge-db",
        db_file="tmp/knowledge.db",
    )

    knowledge = Knowledge(
        name="AgentOS Knowledge",
        description="Local content managed through the AgentOS knowledge API.",
        contents_db=db,
        vector_db=ChromaDb(
            collection="agentos_knowledge",
            path="tmp/knowledge_chroma",
            persistent_client=True,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )

    knowledge_assistant = Agent(
        id="knowledge-assistant",
        name="Knowledge Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
    Search the knowledge base before answering questions about stored content.
    Quote the relevant passage and keep the answer brief.
    """,
    )

    agent_os = AgentOS(
        id="knowledge-os",
        telemetry=False,
        description="AgentOS serving one local knowledge base.",
        db=db,
        agents=[knowledge_assistant],
        knowledge=[knowledge],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
