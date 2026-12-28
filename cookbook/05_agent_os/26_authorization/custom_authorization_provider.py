"""Use the tier on a verified identity to decide which agents it can see and run."""

from typing import List, Set

from agno.os.authz import AuthorizationContext, AuthorizationProvider

TIER_ACTIONS = {
    "reader": {"read"},
    "runner": {"read", "run"},
    "owner": {"read", "run", "write"},
}


class TierAuthorizationProvider(AuthorizationProvider):
    def check(self, ctx: AuthorizationContext) -> bool:
        if not ctx.resource_type or not ctx.action:
            return True  # Defer non-resource requests to the route gate.
        tier = ctx.claims.get("tier")
        return (
            ctx.resource_type == "agents"
            and isinstance(tier, str)
            and ctx.action in TIER_ACTIONS.get(tier, set())
        )

    def authorize_route(
        self, ctx: AuthorizationContext, required_scopes: List[str]
    ) -> bool:
        if not required_scopes:
            return True
        # This policy covers one agent action at a time. It grants no directory or platform access.
        return (
            ctx.resource_type == "agents"
            and bool(ctx.action)
            and all(scope == f"agents:{ctx.action}" for scope in required_scopes)
            and self.check(ctx)
        )

    def accessible_resource_ids(self, ctx: AuthorizationContext) -> Set[str]:
        return (
            {"*"}
            if ctx.resource_type == "agents" and ctx.action and self.check(ctx)
            else set()
        )


def main() -> None:
    # Use Authorization(authorization_provider=provider) to install this policy on AgentOS.
    provider = TierAuthorizationProvider()
    for tier in ("reader", "runner", "owner", "unknown", None):
        claims = {"tier": tier} if tier else {}
        print("Tier", tier)
        for action in ("read", "run", "write"):
            request = AuthorizationContext(
                principal_id="alice",
                claims=claims,
                resource_type="agents",
                resource_id="research-agent",
                action=action,
            )
            allowed = provider.authorize_route(request, [f"agents:{action}"])
            print(action, "allowed" if allowed else "blocked")


if __name__ == "__main__":
    main()
