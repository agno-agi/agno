"""Expose one writing assistant with public quotas and optional operator access."""

from argparse import ArgumentParser
from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, CORSConfig
from agno.os.public import PublicSurface, RateLimit
from fastapi import FastAPI


def app(operators: bool = False) -> FastAPI:
    db = PostgresDb(db_url=environ["AGENTOS_DEMO_DB_URL"])
    assistant = Agent(
        id="assistant",
        name="Writing Assistant",
        model="openai:gpt-6.1-terra",
        instructions="""\
Edit the supplied text for clarity.
Preserve its meaning and return only the revision.
""",
        db=db,
        add_history_to_context=True,
    )
    origins = ["https://your-product.example"]
    if operators:
        origins.append("https://os.agno.com")
    return AgentOS(
        id="product-assistant",
        db=db,
        agents=[assistant],
        public=PublicSurface(
            agents=[assistant],
            limits={"run": RateLimit(client_per_minute=10, global_per_minute=50)},
            enforce_browser_origins=operators,
        ),
        authorization=operators,
        cors=CORSConfig(origins=origins),
    ).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--operators",
        action="store_true",
        help="Enable JWT authorization alongside public runs.",
    )
    args = parser.parse_args()
    uvicorn.run(app(operators=args.operators), host="127.0.0.1", port=7777)
