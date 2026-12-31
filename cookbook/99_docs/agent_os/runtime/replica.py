"""Submit a background run on one replica and resume it through another."""

from argparse import ArgumentParser
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, QueueConfig, RedisCoordination
from fastapi import FastAPI


def app() -> FastAPI:
    # Both replicas need the same jobs and sessions, event stream and cancellation keys.
    db = PostgresDb(
        db_url=getenv("REPLICA_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
    )
    redis = RedisCoordination(
        url=getenv("REPLICA_REDIS_URL", "redis://localhost:6379"),
        key_prefix="resumable-stream-demo",
    )
    agent = Agent(
        id="resumable-stream-agent",
        name="Resumable Stream Agent",
        model="openai:gpt-6.1-terra",
        db=db,
    )
    return AgentOS(
        agents=[agent],
        db=db,
        queue=QueueConfig(durable=True, redis=redis, max_attempts=1),
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=7777)
    args = parser.parse_args()
    uvicorn.run(app, factory=True, host="127.0.0.1", port=args.port)
