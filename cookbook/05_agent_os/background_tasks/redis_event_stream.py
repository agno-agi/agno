"""Resume an agent stream on a second server using Redis."""

import argparse
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.redis import RedisDb
from agno.os import AgentOS, QueueConfig
from fastapi import FastAPI


def app() -> FastAPI:
    url = getenv("REDIS_URL")
    if not url:
        raise SystemExit("Set REDIS_URL to a dedicated demo Redis instance.")
    db = RedisDb(db_url=url)
    agent = Agent(
        name="Resumable Stream Agent",
        id="resumable-stream-agent",
        model="openai:gpt-6.1-terra",
        db=db,
    )

    agent_os = AgentOS(
        telemetry=False,
        description="AgentOS with cross-container background run coordination",
        agents=[agent],
        queue=QueueConfig(
            max_concurrency=16,
            redis=url,
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=7777)
    args = parser.parse_args()
    uvicorn.run(app(), host="127.0.0.1", port=args.port)
