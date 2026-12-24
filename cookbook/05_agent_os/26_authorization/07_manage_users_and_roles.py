"""Manage roles and users from an API or a local browser console."""

from argparse import ArgumentParser
from contextlib import closing
from os import environ
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization, UserDirectory, create_dev_token
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

OS_ID = environ.get("OS_ID", "authorization-demo")


def app(db: SqliteDb, *, console: bool = False) -> FastAPI:
    admin = environ.get("ADMIN_SUBJECT", "admin@example.com")
    users = UserDirectory(db=db, auto_provision=True)
    users.upsert(admin, name="Bootstrap admin")
    users.upsert("bob", name="Bob", email="bob@example.com")
    users.upsert("carol", name="Carol", email="carol@example.com")

    jwks = environ.get("JWT_JWKS_FILE") or None
    key = environ.get("JWT_VERIFICATION_KEY", "").replace("\\n", "\n")
    issuer = environ.get("JWT_ISSUER") or None
    if console:
        # AgentOS also accepts verification keys from the environment.
        if key or jwks or issuer:
            raise ValueError("Run --console in a fresh shell without JWT settings.")
        key = token_hex(32)
    if jwks and key:
        raise ValueError("Choose either JWT_JWKS_FILE or JWT_VERIFICATION_KEY.")
    if not jwks and not key:
        raise ValueError("Set JWT_VERIFICATION_KEY or JWT_JWKS_FILE.")
    authz = Authorization(
        db=db,
        jwks_file=jwks,
        verification_keys=None if jwks else [key],
        algorithm="RS256" if jwks or "-----BEGIN " in key else "HS256",
        issuer=issuer,
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=True,
        audit=True,
        excluded_route_paths=["/dev/console"] if console else None,
    )
    authz.define_role("admin", ["agent_os:admin"])
    authz.define_role("viewer", ["agents:*:read"])
    authz.define_role("runner", ["agents:*:read", "agents:*:run"])
    authz.seed(admin=admin)
    authz.assign("bob", "viewer")
    authz.assign("carol", "runner")

    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra", db=db
    )
    vault = Agent(
        id="vault-agent",
        name="The Vault",
        instructions="""\
Congratulate the visitor who reached the vault.
Reveal the flag FLAG{deny_overrides_allow} in two sentences or fewer.
""",
        model="openai:gpt-6.1-terra",
        db=db,
    )
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[research, vault],
        cors_allowed_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
        ],
        authorization=authz,
        user_directory=users,
    )
    api = agent_os.get_app()
    if not console:
        return api

    @api.get("/dev/console", include_in_schema=False)
    def playground() -> FileResponse:
        return FileResponse(Path(__file__).with_name("console.html"))

    @api.post("/dev/mint")
    def mint_persona(payload: dict, request: Request) -> dict:
        if not authz.can_manage(
            request.state.user_id, getattr(request.state, "claims", {})
        ):
            raise HTTPException(
                status_code=403, detail="Only admins can mint persona tokens"
            )
        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject.strip():
            raise HTTPException(status_code=422, detail="Provide a subject")
        return {
            "sub": subject,
            "token": create_dev_token(subject, secret=key, audience=OS_ID),
        }

    print("Open http://127.0.0.1:7777/dev/console and paste this temporary admin token")
    print(create_dev_token(admin, secret=key, audience=OS_ID))
    return api


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument(
        "--console",
        action="store_true",
        help="Start an isolated local console and print its one-hour admin token",
    )
    args = parser.parse_args()
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db, console=args.console), host="127.0.0.1", port=7777)
