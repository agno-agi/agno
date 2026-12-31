"""List shared handbook entries alongside each reader's private notes."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory

import uvicorn
from agno.agent import Agent
from agno.db.schemas.knowledge import KnowledgeRow
from agno.db.sqlite import SqliteDb
from agno.knowledge.knowledge import Knowledge
from agno.os import AgentOS, Authorization
from fastapi import FastAPI

OS_ID = "knowledge-isolation-security-demo"


def app(db: SqliteDb) -> FastAPI:
    handbook = Knowledge(name="handbook", contents_db=db)
    # A row without an owner is shared. These are metadata rows only.
    for content_id, name, owner in [
        ("company-handbook", "Company handbook", None),
        ("retired-handbook", "Retired handbook", None),
        ("alice-notes", "Alice notes", "alice"),
        ("bob-notes", "Bob notes", "bob"),
    ]:
        db.upsert_knowledge_content(
            KnowledgeRow(
                id=content_id,
                name=name,
                description="Demo handbook entry",
                user_id=owner,
                linked_to=handbook.name,
            )
        )

    agent = Agent(
        id="knowledge-agent",
        name="Knowledge Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        knowledge=handbook,
    )
    authz = Authorization(
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
    )

    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[agent],
        knowledge=[handbook],
        user_isolation=True,
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db), host="127.0.0.1", port=7777)
