"""Check which agents a support engineer can run before serving the API."""

from agno.db.sqlite import SqliteDb
from agno.os.authz import Authorization, AuthorizationContext, AuthorizationProvider

if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    authz = Authorization(db=db, trust_token_scopes=False)
    authz.define_role("support-engineer", ["agents:support:run"])
    authz.assign("support-user-1", "support-engineer")

    provider = authz.provider
    if not isinstance(provider, AuthorizationProvider):
        raise RuntimeError("Define a managed role before checking access.")

    for agent_id in ("support", "internal"):
        request = AuthorizationContext(
            principal_id="support-user-1",
            resource_type="agents",
            resource_id=agent_id,
            action="run",
        )
        print(agent_id, "allowed" if provider.check(request) else "blocked")
