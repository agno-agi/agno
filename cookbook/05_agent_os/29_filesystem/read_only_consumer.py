"""
AgentOS File System - Read-Only Consumer
========================================

Two agents share one namespace with different permissions. The recorder owns
the records and gets the full tool surface. The answerer holds the same store
as ``FileSystem(..., read_only=True)``, so it gets three read tools and nothing
that could change the records.

AgentOS lists both agents as objects on the shared filesystem: the answerer has
``access="read_only"``; the recorder omits ``access``, which defaults to ``"full"``.

Prerequisites: OPENAI_API_KEY is needed only for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/read_only_consumer.py
Try: Connect Agno OS to http://localhost:7777 and open File System, or
     curl http://localhost:7777/config | jq .filesystem
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(
        id="filesystem-db",
        db_file="tmp/filesystem_read_only.db",
    )

    decisions = FileSystem(db, namespace="research/decisions")
    # The same store, read-only: same backend and namespace, so the same files.
    decisions_read_only = FileSystem(db, namespace="research/decisions", read_only=True)

    # A FileSystem gives the agent the default read-write tools and instructions.
    recorder = Agent(
        id="recorder",
        name="Decision Recorder",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=decisions,
        instructions="""\
Record engineering decisions in decisions/<year>-<month>.md.
Append each decision on a new line.
""",
    )

    # A read-only FileSystem gives the agent only the read tools, with the
    # matching read-only instructions.
    answerer = Agent(
        id="answerer",
        name="Decision Answerer",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=decisions_read_only,
        instructions="""\
Look up past engineering decisions before answering.
Name the file that supports your answer.
""",
    )

    agent_os = AgentOS(
        id="filesystem-os",
        description="AgentOS with a writer and a read-only consumer on one filesystem.",
        db=db,
        agents=[recorder, answerer],
    )

    if decisions.read("decisions/2026-09.md") is None:
        decisions.write(
            "decisions/2026-09.md",
            "vector db: pgvector approved for production\n",
            overwrite=False,
        )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
