"""Serve a DSPy question-answering program on a local AgentOS."""

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    import dspy
    from agno.agents.dspy import DSPyAgent

    agent = DSPyAgent(
        name="DSPy Assistant",
        program=dspy.ChainOfThought("question -> answer"),
        lm=dspy.LM("openai/gpt-6.1-terra"),
    )
    return AgentOS(
        agents=[agent],
        tracing=True,
        db=SqliteDb(db_file="tmp/dspy_agent.db"),
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
