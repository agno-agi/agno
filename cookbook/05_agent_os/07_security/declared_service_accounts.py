"""Issue a credential for a deployment hook and call a private workflow.

Run locally with SQLite, or set PAGE_DEMO_DB_URL to a dedicated PostgreSQL
database to also enable anonymous Docs chat. No model or external issuer is needed.
"""

import secrets
import time
from os import getenv
from pathlib import Path
from tempfile import TemporaryDirectory

import jwt
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.authz import Authorization, Role, ServiceAccount
from agno.os.public import PublicSurface
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi.testclient import TestClient
from pydantic import BaseModel


class Release(BaseModel):
    revision: str


def sync(step_input: StepInput) -> StepOutput:
    return StepOutput(content={"synced": step_input.input.revision})


def run_demo(directory: str) -> None:
    url = getenv("PAGE_DEMO_DB_URL")
    db = (
        PostgresDb(db_url=url)
        if url
        else SqliteDb(db_file=str(Path(directory) / "docs.db"))
    )
    docs = Agent(id="docs", name="Docs")
    sync_docs = Workflow(
        id="sync-docs",
        name="Sync docs",
        input_schema=Release,
        db=db,
        steps=[Step(name="Sync", executor=sync)],
    )

    # Deployment code declares the role and identity. Startup creates no bearer token.
    role = Role(
        "docs-sync", scopes=["workflows:sync-docs:run", "workflows:sync-docs:read"]
    )
    worker = ServiceAccount(name="docs-sync-worker", role=role)
    key = secrets.token_urlsafe(
        48
    )  # Local demo only. Use your issuer's verification key in production.
    auth = Authorization(
        roles=[role],
        service_accounts=[worker],
        verification_keys=[key],
        algorithm="HS256",
    )
    agent_os = AgentOS(
        id="docs",
        db=db,
        agents=[docs],
        workflows=[sync_docs],
        public=PublicSurface(namespace="docs-demo", agents=[docs]) if url else None,
        authorization=auth,
        user_isolation=True,
    )
    admin = jwt.encode(
        {
            "sub": "operator",
            "aud": "docs",
            "scopes": ["agent_os:admin"],
            "exp": int(time.time()) + 300,
        },
        key,
        algorithm="HS256",
    )
    operator = {"Authorization": "Bearer " + admin}

    with TestClient(agent_os.get_app()) as client:
        # An administrator performs this step once per integration.
        accounts = client.get("/service-accounts", headers=operator)
        accounts.raise_for_status()
        account = next(
            item for item in accounts.json()["data"] if item["name"] == worker.name
        )
        path = f"/service-accounts/{account['id']}/tokens"
        issued = client.post(
            path,
            headers=operator,
            json={"name": "github-actions", "expires_in_days": 90},
        )
        issued.raise_for_status()
        credential = issued.json()
        try:
            # In production the hook reads only this token from a GitHub Actions secret.
            headers = {"Authorization": "Bearer " + credential["token"]}
            route = "/workflows/sync-docs/runs"
            response = client.post(
                route,
                headers=headers,
                data={"message": '{"revision":"release"}', "stream": "false"},
            )
            response.raise_for_status()
            run = response.json()
            poll = client.get(
                f"{route}/{run['run_id']}",
                headers=headers,
                params={"session_id": run["session_id"]},
            )
            poll.raise_for_status()
            assert poll.json()["user_id"] == "sa:docs-sync-worker"
            print("The deployment hook started and read its private workflow run.")
        finally:
            client.delete(
                f"{path}/{credential['id']}", headers=operator
            ).raise_for_status()
        assert (
            client.post(
                route, headers=headers, data={"message": '{"revision":"release"}'}
            ).status_code
            == 401
        )
        print("The revoked credential was rejected.")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        run_demo(directory)
