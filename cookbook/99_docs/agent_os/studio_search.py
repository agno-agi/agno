"""Offer a model and web search toolkit to Studio authors."""

from os import environ

import uvicorn
from agno.db.postgres import PostgresDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.registry import Registry
from agno.tools.websearch import WebSearchTools
from fastapi import FastAPI


def app() -> FastAPI:
    db = PostgresDb(db_url=environ["AGENTOS_DEMO_DB_URL"], id="studio-db")
    registry = Registry(
        name="Research catalog",
        tools=[WebSearchTools()],
        models=[OpenAIResponses(id="gpt-6.1-terra")],
        dbs=[db],
    )
    return AgentOS(
        id="my-app",
        db=db,
        tracing=True,
        registry=registry,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
