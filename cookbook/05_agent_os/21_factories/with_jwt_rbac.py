"""Select workspace tools from a verified JWT role."""

from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe

import jwt
from agno.agent import Agent, AgentFactory
from agno.db.sqlite import SqliteDb
from agno.factory import FactoryPermissionError, RequestContext
from agno.os import AgentOS
from agno.os.middleware import JWTMiddleware

JWT_SECRET = token_urlsafe(32)

db = SqliteDb(id="jwt-rbac-factory-db", db_file="tmp/21_factories_jwt_rbac.db")


def list_documents() -> str:
    """List documents visible in the workspace."""
    return "Documents: architecture.md, roadmap.md"


def invite_member(email: str) -> str:
    """Preview an invitation without sending a message."""
    return f"Demo invitation for {email}. No message was sent."


def build_workspace_agent(ctx: RequestContext) -> Agent:
    """Grant tools from verified claims, never from factory_input."""
    role = ctx.trusted.claims.get("role")
    if role not in {"viewer", "admin"}:
        raise FactoryPermissionError("role must be viewer or admin")

    tools = [list_documents]
    if role == "admin":
        tools.append(invite_member)

    scopes = ", ".join(sorted(ctx.trusted.scopes)) or "none"
    return Agent(
        model="openai:gpt-6.1-terra",
        tools=tools,
        instructions=f"""\
The verified caller is a {role} with scopes {scopes}.
Use only the tools granted to this request and report their result.
""",
    )


workspace_factory = AgentFactory(
    id="workspace-assistant",
    name="JWT Workspace Assistant",
    description="Grants tools from verified JWT role claims.",
    db=db,
    factory=build_workspace_agent,
)

agent_os = AgentOS(
    id="jwt-rbac-factory-os",
    description="AgentOS passing trusted JWT claims into a factory.",
    agents=[workspace_factory],
)

app = agent_os.get_app()
app.add_middleware(
    JWTMiddleware,
    verification_keys=[JWT_SECRET],
    algorithm="HS256",
    validate=True,
    authorization=False,
)

if __name__ == "__main__":
    for role in ("viewer", "admin", "guest"):
        claims = {
            "sub": f"{role}-user",
            "role": role,
            "scopes": ["workspace:read"],
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        }
        print(f"{role} token: {jwt.encode(claims, JWT_SECRET, algorithm='HS256')}")
    agent_os.serve(app=app, host="127.0.0.1")
