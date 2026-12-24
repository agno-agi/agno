"""Compare an ordinary team with Super Agent under the same roles and token scopes."""

from agno.db.sqlite import SqliteDb
from agno.os.authz import (
    PLATFORM,
    READ,
    RUN,
    Authorization,
    AuthorizationContext,
    AuthorizationProvider,
    Role,
)


def main() -> None:
    db = SqliteDb(db_url="sqlite:///:memory:")
    authz = Authorization(
        db=db,
        roles=[
            Role("member", scopes=[*READ, *RUN]),
            Role("platform", scopes=[*READ, *RUN, *PLATFORM]),
            Role("admin", scopes=["agent_os:admin"]),
        ],
        trust_token_scopes=True,
    )
    authz.assign("mia", "member")
    authz.assign("paul", "platform")
    authz.seed(admin="ada")

    provider = authz.provider
    if not isinstance(provider, AuthorizationProvider):
        raise RuntimeError("Define a managed role before checking access.")

    for subject, scopes in [
        ("mia", []),
        ("paul", []),
        ("ada", []),
        ("operator", ["teams:read"]),
        ("operator", ["teams:*:read"]),
        ("operator", ["teams:superagent:read"]),
    ]:
        print(subject, authz.roles_of(subject) or scopes)
        for team in ("support", "superagent"):
            request = AuthorizationContext(
                principal_id=subject,
                scopes=scopes,
                resource_type="teams",
                resource_id=team,
                action="read",
                admin_scope="agent_os:admin",
            )
            print(team, "visible" if provider.check(request) else "hidden")


if __name__ == "__main__":
    main()
