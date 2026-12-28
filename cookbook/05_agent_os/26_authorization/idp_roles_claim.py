"""Resolve verified identity provider claims against locally defined roles."""

from agno.db.sqlite import SqliteDb
from agno.os.authz import Authorization, AuthorizationContext, AuthorizationProvider


def main() -> None:
    db = SqliteDb(db_url="sqlite:///:memory:")
    authz = Authorization(db=db, roles_claim="roles", trust_token_scopes=False)
    authz.define_role("viewer", ["agents:*:read"])
    authz.define_role("member", ["agents:*:read", "agents:research-agent:run"])
    authz.define_role("admin", ["agent_os:admin"])
    authz.assign("erin", "viewer")

    provider = authz.provider
    if not isinstance(provider, AuthorizationProvider):
        raise RuntimeError("Define a managed role before checking access.")

    # Simulate the claims AgentOS passes to the provider after JWT verification.
    identities: list[tuple[str, dict]] = [
        ("alice", {"roles": ["member"]}),
        ("bob", {"roles": "viewer"}),
        ("carol", {"roles": ["unknown"]}),
        ("dave", {}),
        ("erin", {}),
        ("erin", {"roles": ["member"]}),
        ("root", {"roles": ["admin"]}),
    ]
    for subject, claims in identities:
        print(subject, claims)
        for action in ("read", "run"):
            request = AuthorizationContext(
                principal_id=subject,
                claims=claims,
                resource_type="agents",
                resource_id="research-agent",
                action=action,
            )
            print(action, "allowed" if provider.check(request) else "blocked")
        print("manage roles", authz.can_manage(subject, claims))


if __name__ == "__main__":
    main()
