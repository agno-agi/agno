"""Serve a research agent with managed roles and an optional user directory."""

from argparse import ArgumentParser
from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, Authorization, UserDirectory
from fastapi import FastAPI


def create_app(directory: bool = False) -> FastAPI:
    admin = environ["AGNO_ADMIN_SUBJECT"].strip()
    if not admin or admin == "user-123":
        raise ValueError("Choose an administrator distinct from the demo user.")
    os_id = "managed-users-os" if directory else "managed-roles-os"
    authz = Authorization(
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="RS256",
        verify_audience=True,
        audience=os_id,
        audit=True,
    )
    authz.define_role("admin", ["agent_os:admin"])
    authz.define_role("viewer", ["agents:read"])
    if not directory:
        authz.define_role(
            "runner", ["agents:research-agent:read", "agents:research-agent:run"]
        )
    authz.seed(admin=admin)
    authz.assign("user-123", "viewer" if directory else "runner")

    # Use a separate disposable database for each mode. Roles persist across runs.
    db = PostgresDb(db_url=environ["COOKBOOK_DB_URL"])
    users = None
    if directory:
        users = UserDirectory(db=db, auto_provision=False)
        users.upsert(admin, name="Runtime administrator")
        users.upsert("user-123", email="user@example.com", name="Example User")

    agent = Agent(id="research-agent", model="openai:gpt-6.1-terra")
    return AgentOS(
        id=os_id,
        agents=[agent],
        db=db,
        authorization=authz,
        user_directory=users,
        user_isolation=True,
    ).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory",
        action="store_true",
        help="Add profiles and give the demo user read access only.",
    )
    uvicorn.run(create_app(parser.parse_args().directory), host="127.0.0.1", port=7777)
