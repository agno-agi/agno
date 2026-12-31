"""Manage a declared service account from the AgentOS UI.

Connect http://127.0.0.1:7777 with JWT enabled. Set JWT_VERIFICATION_KEY
in .env to the connection's public PEM key. This local demo verifies the
signature and skips audience matching. Run from the repository root:

    python cookbook/05_agent_os/07_security/declared_service_accounts_server.py

Open User Management > Service Accounts > docs-sync-worker to issue a token.
SQLite persists across restarts. Set PAGE_DEMO_DB_URL to a dedicated PostgreSQL
database to expose only Docs through PublicSurface. Sync docs needs no model.
"""

from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.authz import Authorization, Role, ServiceAccount
from agno.os.public import PublicSurface
from agno.workflow import Step, StepInput, StepOutput, Workflow
from dotenv import load_dotenv
from pydantic import BaseModel


class Release(BaseModel):
    revision: str


def sync(step_input: StepInput) -> StepOutput:
    """Echo the revision so the caller can verify the run without indexing real docs."""
    release = Release.model_validate(step_input.input)
    return StepOutput(content={"synced": release.revision})


def build_agent_os() -> AgentOS:
    load_dotenv(dotenv_path=Path.cwd() / ".env")
    if not getenv("JWT_VERIFICATION_KEY"):
        raise ValueError(
            "Set JWT_VERIFICATION_KEY to the public PEM from the connection settings."
        )

    docs = Agent(id="docs", name="Docs", model="openai:gpt-6.1-terra")
    db: BaseDb
    public = None
    if url := getenv("PAGE_DEMO_DB_URL"):
        from agno.db.postgres import PostgresDb

        db = PostgresDb(db_url=url)
        public = PublicSurface(namespace="docs-demo", agents=[docs])
    else:
        Path("tmp").mkdir(exist_ok=True)
        db = SqliteDb(db_file="tmp/docs-sync-demo.db")

    sync_docs = Workflow(
        id="sync-docs",
        name="Sync docs",
        input_schema=Release,
        db=db,
        steps=[Step(name="Sync", executor=sync)],
    )
    role = Role(
        "docs-sync", scopes=["workflows:sync-docs:run", "workflows:sync-docs:read"]
    )
    worker = ServiceAccount(name="docs-sync-worker", role=role)

    # The control plane signs administrator JWTs. The administrator issues the
    # worker's credentials separately through the Service Accounts page.
    return AgentOS(
        id="docs-sync-demo",
        name="Docs credential demo",
        db=db,
        agents=[docs],
        workflows=[sync_docs],
        public=public,
        authorization=Authorization(
            roles=[role],
            service_accounts=[worker],
            audit=True,
        ),
        user_isolation=True,
        cors_allowed_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        telemetry=False,
    )


if __name__ == "__main__":
    agent_os = build_agent_os()
    agent_os.serve(app=agent_os.get_app(), host="127.0.0.1", port=7777)
