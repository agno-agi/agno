"""Let two collaborators run successive drafts in one task owner's session."""

import json
from os import getenv
from secrets import token_urlsafe
from time import time

import jwt
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, QueueConfig
from agno.os.authz import Authorization
from agno.workflow import Step, StepInput, StepOutput, Workflow

secret = token_urlsafe(32)


def demo_token(user: str) -> str:
    """Issue a local token for a collaborator who can run the workflow."""
    claims = {
        "sub": user,
        "aud": "task-ownership",
        "exp": int(time()) + 900,
        "scopes": [
            "goals:read",
            "projects:read",
            "tasks:read",
            "tasks:write",
            "wiki:read",
            "workflows:run",
        ],
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def draft(step_input: StepInput) -> StepOutput:
    brief = json.loads(step_input.input)["brief"]
    return StepOutput(content=f"Release note for review: {brief}")


queue_db = PostgresDb(
    db_url=getenv(
        "COMPANY_QUEUE_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
    ),
    db_schema="company_ownership_demo",
)
db = (
    SqliteDb(db_file="tmp/company_ownership_demo.db")
    if getenv("COMPANY_DB") == "sqlite"
    else queue_db
)
writer = Workflow(id="draft", db=db, steps=[Step(name="Draft", executor=draft)])
agent_os = AgentOS(
    id="task-ownership",
    db=db,
    workflows=[writer],
    goals=[],
    authorization=Authorization(verification_keys=[secret], algorithm="HS256"),
    user_isolation=True,
    queue=QueueConfig(durable=True, db=queue_db),
)
app = agent_os.get_app()

if __name__ == "__main__":
    for name in ("alice", "bob"):
        print(f"{name} token: {demo_token(name)}")
    agent_os.serve(app=app, host="127.0.0.1")
