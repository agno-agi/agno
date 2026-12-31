"""Compare exact and preview origins for a public documentation agent."""

import argparse
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, CORSConfig
from agno.os.public import PublicSurface
from fastapi import FastAPI


def app() -> FastAPI:
    db_url = getenv("PAGE_DEMO_DB_URL")
    if not db_url:
        raise SystemExit("Set PAGE_DEMO_DB_URL to a dedicated PostgreSQL database.")
    db = PostgresDb(db_url=db_url)
    agent = Agent(id="docs", model="openai:gpt-6.1-terra", db=db)
    agent_os = AgentOS(
        telemetry=False,
        id="browser-origin-demo",
        agents=[agent],
        db=db,
        public=PublicSurface(agents=[agent], enforce_browser_origins=True),
        cors=CORSConfig(
            origins=["https://docs.example.com", "https://os.agno.com"],
            origin_regex=r"https://docs-[a-z0-9-]+\.example\.com",
            merge_base_app=False,
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Build the app without starting the server.",
    )
    args = parser.parse_args()
    application = app()
    if args.check:
        print(
            "Allowed origins include docs.example.com and matching docs preview hosts."
        )
    else:
        uvicorn.run(application, host="127.0.0.1", port=8000)
