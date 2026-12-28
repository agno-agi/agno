"""Give each caller a fresh assistant that greets them by name."""

from argparse import ArgumentParser

from agno.agent import Agent, AgentFactory
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.os import AgentOS
from fastapi import FastAPI


def build_tenant_agent(ctx: RequestContext) -> Agent:
    """Use the name the caller provided for this local demo."""
    tenant = ctx.user_id or "anonymous"
    return Agent(
        model="openai:gpt-6.1-terra",
        instructions=f"""\
Greet {tenant} by name.
Suggest a first step for the project in their message.
""",
    )


def app() -> FastAPI:
    db = SqliteDb(id="basic-factory-db", db_file="tmp/21_factories_basic.db")
    tenant_factory = AgentFactory(
        id="tenant-assistant",
        name="Tenant Assistant",
        description="Builds a fresh tenant-aware Agent for every request.",
        db=db,
        factory=build_tenant_agent,
    )

    agent_os = AgentOS(
        id="basic-factory-os",
        description="AgentOS resolving one AgentFactory per request.",
        agents=[tenant_factory],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--preview",
        metavar="USER",
        help="Show the instructions without making a model call.",
    )
    args = parser.parse_args()
    if args.preview is not None:
        assistant = build_tenant_agent(RequestContext(user_id=args.preview))
        print(assistant.instructions)
    else:
        import uvicorn

        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
