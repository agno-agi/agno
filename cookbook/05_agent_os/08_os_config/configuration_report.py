"""Serve a configuration report with more detail for administrators."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.os.authz import UserDirectory
from fastapi import FastAPI

OS_ID = "configuration-report-os"


def app() -> FastAPI:
    authorization = Authorization(
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=False,
        audit=True,
    )
    authorization.define_role("admin", ["agent_os:admin"])
    authorization.define_role("member", ["config:read", "agents:*:read"], default=True)
    authorization.seed(admin="alice")
    authorization.assign("bob", "member")

    support = Agent(
        id="support-agent",
        name="Support Agent",
        model="openai:gpt-6.1-terra",
    )
    agent_os = AgentOS(
        id=OS_ID,
        agents=[support],
        db=SqliteDb(db_file="tmp/configuration_report.db"),
        authorization=authorization,
        user_directory=UserDirectory(auto_provision=True),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
