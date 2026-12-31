"""Set reasoning effort from a verified subscription tier."""

from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from typing import Literal

import jwt
from agno.agent import Agent, AgentFactory
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.middleware import JWTMiddleware

JWT_SECRET = token_urlsafe(32)
ReasoningEffort = Literal["low", "high"]
TIER_REASONING: dict[str, ReasoningEffort] = {
    "standard": "low",
    "enterprise": "high",
}

db = SqliteDb(
    id="tiered-model-factory-db",
    db_file="tmp/21_factories_tiered_model.db",
)


def build_tiered_agent(ctx: RequestContext) -> Agent:
    """Build one model configuration from a verified subscription tier."""
    tier = str(ctx.trusted.claims.get("tier", "standard"))
    effort = TIER_REASONING.get(tier, TIER_REASONING["standard"])
    return Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort=effort),
        instructions=f"""\
The verified subscription tier is {tier}.
Name the tier, then answer the question concisely.
""",
    )


tiered_factory = AgentFactory(
    id="tiered-assistant",
    name="Tiered Assistant",
    description="Selects an approved model configuration from a trusted tier.",
    db=db,
    factory=build_tiered_agent,
)

agent_os = AgentOS(
    id="tiered-model-factory-os",
    description="AgentOS selecting model configuration per verified request.",
    agents=[tiered_factory],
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
    for tier in ("standard", "enterprise"):
        claims = {
            "sub": f"{tier}-subscriber",
            "tier": tier,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        }
        print(f"{tier} token: {jwt.encode(claims, JWT_SECRET, algorithm='HS256')}")
    agent_os.serve(app=app, host="127.0.0.1")
