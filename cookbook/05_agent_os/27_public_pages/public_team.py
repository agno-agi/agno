"""Publish the support team while keeping its researcher private."""

import argparse
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from agno.os.public import PublicSurface
from agno.team import Team
from fastapi import FastAPI


def app() -> FastAPI:
    db_url = getenv("PAGE_DEMO_DB_URL")
    if not db_url:
        raise SystemExit("Set PAGE_DEMO_DB_URL to a dedicated PostgreSQL database.")
    db = PostgresDb(db_url=db_url)
    member = Agent(id="researcher", name="Researcher", model="openai:gpt-6.1-terra")
    team = Team(
        id="support",
        name="Support",
        members=[member],
        model="openai:gpt-6.1-terra",
        db=db,
    )
    agent_os = AgentOS(
        telemetry=False,
        id="public-support",
        db=db,
        teams=[team],
        public=PublicSurface(teams=[team]),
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
        print("Public team: support. Private member: researcher.")
    else:
        uvicorn.run(application, host="127.0.0.1", port=7777)
