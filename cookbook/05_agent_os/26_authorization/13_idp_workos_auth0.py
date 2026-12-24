"""Verify an issuer's RS256 token and map the roles claim to Agno permissions."""

import json
from argparse import ArgumentParser
from contextlib import closing
from dataclasses import replace
from os import environ
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from typing import List, Set

import jwt
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.os.authz import (
    AuthorizationContext,
    AuthorizationProvider,
    ScopeAuthorizationProvider,
)
from agno.utils.cryptography import generate_rsa_keys
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm

OS_ID = environ.get("OS_ID", "authorization-demo")
ROLE_PERMISSIONS = {
    "member": ["agents:*:read", "agents:research-agent:run"],
    "admin": ["agent_os:admin"],
}


class RoleClaimAuthorizationProvider(AuthorizationProvider):
    def __init__(self):
        self.policy = ScopeAuthorizationProvider()

    def permissions(self, ctx: AuthorizationContext) -> AuthorizationContext:
        roles = ctx.claims.get("roles", [])
        if isinstance(roles, str):
            roles = [roles]
        if not isinstance(roles, list) or not all(
            isinstance(role, str) for role in roles
        ):
            roles = []
        # Only mapped roles contribute scopes. Ignore raw token scopes.
        scopes = [scope for role in roles for scope in ROLE_PERMISSIONS.get(role, [])]
        return replace(ctx, scopes=scopes, admin_scope="agent_os:admin")

    def check(self, ctx: AuthorizationContext) -> bool:
        return self.policy.check(self.permissions(ctx))

    def authorize_route(
        self, ctx: AuthorizationContext, required_scopes: List[str]
    ) -> bool:
        return self.policy.authorize_route(self.permissions(ctx), required_scopes)

    def accessible_resource_ids(self, ctx: AuthorizationContext) -> Set[str]:
        return self.policy.accessible_resource_ids(self.permissions(ctx))


def local_issuer(folder: str) -> str:
    """Write only the public key and sign a temporary member token."""
    private_key, public_key = generate_rsa_keys()
    algorithm = RSAAlgorithm(RSAAlgorithm.SHA256)
    jwk = json.loads(algorithm.to_jwk(algorithm.prepare_key(public_key)))
    jwk.update({"kid": "local", "use": "sig", "alg": "RS256"})
    path = Path(folder) / "jwks.json"
    path.write_text(json.dumps({"keys": [jwk]}), encoding="utf-8")
    print("Temporary member token for this server")
    print(
        jwt.encode(
            {
                "sub": "alice",
                "roles": ["member"],
                "aud": OS_ID,
                "iss": "https://issuer.example.com/",
                "exp": int(time()) + 3600,
            },
            private_key,
            algorithm="RS256",
            headers={"kid": "local"},
        )
    )
    return str(path)


def app(db: SqliteDb, jwks_file: str, issuer: str) -> FastAPI:
    authz = Authorization(
        db=db,
        jwks_file=jwks_file,
        issuer=issuer,
        algorithm="RS256",
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=False,
        authorization_provider=RoleClaimAuthorizationProvider(),
    )

    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra", db=db
    )
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[research],
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use a temporary signing key and print a one-hour member token",
    )
    args = parser.parse_args()
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        if environ.get("JWT_VERIFICATION_KEY"):
            raise ValueError("Use only a JWKS file for this example.")
        if args.demo:
            if environ.get("JWT_JWKS_FILE") or environ.get("JWT_ISSUER"):
                raise ValueError("Run --demo in a fresh shell without JWT settings.")
            jwks_file = local_issuer(folder)
            issuer = "https://issuer.example.com/"
        else:
            jwks_file = environ["JWT_JWKS_FILE"]
            issuer = environ["JWT_ISSUER"]
        uvicorn.run(app(db, jwks_file, issuer), host="127.0.0.1", port=7777)
