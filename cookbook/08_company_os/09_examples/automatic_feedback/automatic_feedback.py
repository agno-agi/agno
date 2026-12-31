"""Propose a documentation fix from a customer report and stop for review."""

from argparse import ArgumentParser
from os import getenv
from pathlib import Path
from secrets import token_urlsafe
from time import time
from typing import Optional

import jwt
import uvicorn
from agno.db.postgres import PostgresDb
from agno.goals import Goal, GoalsConfig, Routine, Source
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager, QueueConfig
from agno.os.authz import Authorization
from fastapi import FastAPI


def app(port: int = 7777, secret: Optional[str] = None) -> FastAPI:
    example_dir = Path(__file__).resolve().parent
    model = OpenAIResponses(id="gpt-6.1-terra")
    db = PostgresDb(
        db_url=getenv("COMPANY_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
        db_schema="feedback_authorized" if secret else "feedback_declared",
    )

    intake = Routine(
        name="feedback-intake",
        instructions="""\
Read the customer report in the Goal's Source.
Use intake_goal_source to propose a single fix with the report as evidence.
Reuse the Docs fixes Project or propose it if needed.
Quote the broken command in the brief and ask for corrected installation text.
Leave the executor empty. Return the proposed text for review without changing files.
""",
        auto_accept=True,
    )
    docs = Goal(
        id="docs",
        name="Docs",
        sources=[Source(type="markdown", reference=str(example_dir / "report.md"))],
        routines=[intake],
    )

    agent_os = AgentOS(
        telemetry=False,
        id="company-auto-accept",
        db=db,
        authorization=Authorization(verification_keys=[secret], algorithm="HS256")
        if secret
        else None,
        goals=GoalsConfig(model=model, goals=[docs], cron="* * * * *"),
        manager=OSManager(model=model, root=example_dir, access_docs=False),
        queue=QueueConfig(durable=True),
        scheduler=True,
        scheduler_base_url=f"http://127.0.0.1:{port}",
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--authorization",
        action="store_true",
        help="Require a temporary admin token and use a separate schema.",
    )
    secret = token_urlsafe(32) if parser.parse_args().authorization else None
    if secret:
        claims = {
            "sub": "alice",
            "aud": "company-auto-accept",
            "scopes": ["agent_os:admin"],
            "exp": int(time()) + 900,
        }
        print(f"Local admin token: {jwt.encode(claims, secret, algorithm='HS256')}")
    port = int(getenv("AGENT_OS_PORT", "7777"))
    uvicorn.run(app(port=port, secret=secret), host="127.0.0.1", port=port)
