"""Serve the Knowledge Agent and give Super Agent access to ingestion."""

from agno.os import AgentOS, OSManager
from agno.tools.knowledge import KnowledgeManagementTools
from fastapi import FastAPI
from knowledge import build_knowledge
from knowledge_agent import build_agent


def create_app() -> FastAPI:
    knowledge = build_knowledge()
    model = "openai:gpt-6.1-terra"

    agent_os = AgentOS(
        db=knowledge.db,
        tracing=True,
        name="My Agent Platform",
        agents=[build_agent(knowledge)],
        manager=OSManager(
            model=model,
            tools=[
                KnowledgeManagementTools(knowledge=knowledge, model=model, max_pages=25)
            ],
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
