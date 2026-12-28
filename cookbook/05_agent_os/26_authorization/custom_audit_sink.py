"""Write role changes and access decisions to a local JSON Lines file."""

import json
from contextlib import closing
from os import environ
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.os.authz import AuditEvent, AuditSink
from fastapi import FastAPI

OS_ID = "authorization-demo"


class JsonLinesAuditSink(AuditSink):
    def __init__(self, path: Path):
        self.path = path
        self.lock = Lock()

    def record(self, event: AuditEvent) -> None:
        with self.lock, self.path.open("a", encoding="utf-8") as stream:
            print(json.dumps(event.to_dict()), file=stream)


def app(db: SqliteDb) -> FastAPI:
    if not db.db_file:
        raise ValueError("Place the audit file next to a file-backed database.")
    path = Path(db.db_file).with_name("audit.jsonl")
    print("Inspect the audit file while the server is running", path)
    authz = Authorization(
        db=db,
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=False,
        audit=JsonLinesAuditSink(path),
    )
    authz.define_role("admin", ["agent_os:admin"])
    authz.define_role("viewer", ["agents:*:read"])
    authz.seed(admin="alice")
    authz.set_role("bob", "viewer", actor="alice")
    authz.set_role_scopes("viewer", ["agents:*:read", "sessions:read"], actor="alice")

    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra", db=db
    )
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[research],
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db), host="127.0.0.1", port=7777)
