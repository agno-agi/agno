"""Offer a support workflow, an urgency check and reusable resources in Studio."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge.knowledge import Knowledge
from agno.learn import LearningMachine
from agno.memory import MemoryManager
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.registry import Registry
from agno.session import SessionSummaryManager
from agno.tools.calculator import CalculatorTools
from agno.tools.websearch import WebSearchTools
from agno.vectordb.pgvector import PgVector
from agno.workflow import Step, StepInput, Workflow
from fastapi import FastAPI
from pydantic import BaseModel


class SupportRequest(BaseModel):
    subject: str
    description: str


def is_urgent(step_input: StepInput) -> bool:
    """Recognize a ticket marked urgent by the sender."""
    text = step_input.input
    return isinstance(text, str) and text.lower().startswith("urgent:")


def app() -> FastAPI:
    db = PostgresDb(db_url=environ["AGENTOS_DEMO_DB_URL"], id="support-db")
    model = OpenAIResponses(id="gpt-6.1-terra")
    triage = Agent(
        name="Triage",
        model="openai:gpt-6.1-terra",
        instructions="Classify the request as billing, account access or technical support.",
    )
    knowledge = Knowledge(
        name="Support articles",
        content_db=db,
        vector_db=PgVector(db=db, table_name="support_articles"),
    )
    registry = Registry(
        name="Support catalog",
        tools=[CalculatorTools(), WebSearchTools()],
        models=[model],
        dbs=[db],
        vector_dbs=[PgVector(db=db, table_name="support_embeddings")],
        schemas=[SupportRequest],
        functions=[is_urgent],
        memory_managers=[
            MemoryManager(
                model=model,
                db=db,
                additional_instructions="Omit personal names from stored preferences.",
            )
        ],
        session_summary_managers=[
            SessionSummaryManager(
                model=model,
                session_summary_prompt="Summarize decisions, open questions and follow-up actions.",
                last_n_runs=10,
            )
        ],
        knowledge=[knowledge],
        learning=[LearningMachine(name="Shared learning", db=db, user_memory=True)],
        workflows=[
            Workflow(
                id="triage-workflow",
                name="Triage workflow",
                steps=[Step(name="Classify", agent=triage)],
            )
        ],
    )
    agent_os = AgentOS(id="support-catalog", registry=registry, db=db, telemetry=False)
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
