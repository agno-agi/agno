"""Serve the deterministic Alder workflow on loopback with a shared demo key."""

import os

import uvicorn
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS
from fastapi import FastAPI
from review import build_review


def create_app() -> FastAPI:
    if not os.getenv("OS_SECURITY_KEY", "").strip():
        raise RuntimeError("Set OS_SECURITY_KEY before starting the local demo.")
    return AgentOS(
        workflows=[build_review()],
        db=InMemoryDb(),
        telemetry=False,
        cors_allowed_origins=["http://localhost:3000"],
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
