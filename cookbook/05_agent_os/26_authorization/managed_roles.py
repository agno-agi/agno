"""Change Bob's role and check access again without changing his identity."""

from agno.db.sqlite import SqliteDb
from agno.os.authz import Authorization, AuthorizationContext, AuthorizationProvider


def main() -> None:
    db = SqliteDb(db_url="sqlite:///:memory:")
    authz = Authorization(db=db, trust_token_scopes=False)
    authz.define_role("admin", ["agent_os:admin"])
    authz.define_role("viewer", ["agents:*:read"])
    authz.define_role("member", ["agents:*:read", "agents:research-agent:run"])
    authz.seed(admin="alice")
    authz.assign("bob", "viewer")

    provider = authz.provider
    if not isinstance(provider, AuthorizationProvider):
        raise RuntimeError("Define a managed role before checking access.")

    def show_access() -> None:
        print("Bob's roles", authz.roles_of("bob"))
        for action in ("read", "run"):
            request = AuthorizationContext(
                principal_id="bob",
                resource_type="agents",
                resource_id="research-agent",
                action=action,
            )
            print(action, "allowed" if provider.check(request) else "blocked")

    print("Alice can manage roles", authz.can_manage("alice"))
    show_access()
    authz.set_role("bob", "member", actor="alice")
    show_access()
    authz.unassign("bob", "member", actor="alice")
    show_access()


if __name__ == "__main__":
    main()
