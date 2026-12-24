"""Give each caller a fresh assistant that greets them by name."""

from agno.agent import Agent, AgentFactory
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.os import AgentOS

db = SqliteDb(id="basic-factory-db", db_file="tmp/21_factories_basic.db")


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
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
