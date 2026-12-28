"""Build a billing and technical support team for each request."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.os import AgentOS
from agno.team import Team, TeamFactory

db = SqliteDb(id="team-factory-db", db_file="tmp/21_factories_team.db")


def build_support_team(ctx: RequestContext) -> Team:
    """Build a tenant-aware billing and technical support Team."""
    tenant = ctx.user_id or "anonymous"
    billing = Agent(
        id="billing-specialist",
        name="Billing Specialist",
        role="Resolve billing questions.",
        model="openai:gpt-6.1-terra",
        instructions=f"Handle billing questions for tenant {tenant}.",
    )
    technical = Agent(
        id="technical-specialist",
        name="Technical Specialist",
        role="Resolve technical questions.",
        model="openai:gpt-6.1-terra",
        instructions=f"Handle technical questions for tenant {tenant}.",
    )
    return Team(
        name="Tenant Support Team",
        model="openai:gpt-6.1-terra",
        members=[billing, technical],
        instructions=f"""\
Coordinate support for {tenant}.
Send billing and technical questions to the matching specialist.
Give {tenant} one answer with the next steps from both specialists.
""",
    )


support_factory = TeamFactory(
    id="tenant-support-team",
    name="Tenant Support Team Factory",
    description="Builds a fresh billing and technical Team per request.",
    db=db,
    factory=build_support_team,
)

agent_os = AgentOS(
    id="team-factory-os",
    description="AgentOS resolving a TeamFactory per request.",
    teams=[support_factory],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
