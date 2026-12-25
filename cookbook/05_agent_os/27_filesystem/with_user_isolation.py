"""
AgentOS File System With User Isolation
=======================================

Run the same assistant as two verified users. Each sees their own files
in the research namespace. Administrators can access other users' files.

Prerequisites: PostgreSQL, JWT_VERIFICATION_KEY (RS256 public PEM), OPENAI_API_KEY for runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/27_filesystem/with_user_isolation.py
Try: Ask one user to save notes/preferences.md and check the other user's file list.
"""

from os import getenv

from agno.agent import Agent
from agno.fs import FileSystem
from agno.fs.local import LocalFileSystem
from agno.os import AgentOS, Authorization
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.db.postgres import PostgresDb
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    public_key = getenv("JWT_VERIFICATION_KEY", "").strip()
    if not public_key:
        raise ValueError(
            "Set JWT_VERIFICATION_KEY to the issuer's RSA public key in PEM format."
        )
    if not isinstance(load_pem_public_key(public_key.encode()), RSAPublicKey):
        raise ValueError("JWT_VERIFICATION_KEY must be an RSA public key.")

    db = PostgresDb(
        id="agentos-knowledge-postgres",
        db_url=getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
    )

    files = FileSystem(
        backend=LocalFileSystem(root="./tmp/agent-files"),
        namespace="research",
    )

    agent = Agent(
        id="personal-assistant",
        name="Personal Assistant",
        model="openai:gpt-6.1-terra",
        filesystem=files,
        instructions="Keep the user's durable notes in your filesystem. Save notes only when asked.",
    )

    agent_os = AgentOS(
        id="isolated-files-os",
        db=db,
        agents=[agent],
        authorization=Authorization(
            verification_keys=[public_key],
            algorithm="RS256",
            audience="isolated-files-os",
            verify_audience=True,
        ),
        user_isolation=True,
        cors_allowed_origins=["http://localhost:3000"],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
