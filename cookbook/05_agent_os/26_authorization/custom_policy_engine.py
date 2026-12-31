"""Keep the role management API and store permissions in a small custom engine."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory
from typing import Dict, List, Optional, Set

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.os.authz import PolicyEngine
from fastapi import FastAPI

OS_ID = "authorization-demo"


def _matches(pattern: str, scope: str) -> bool:
    """'agents:*:read' matches 'agents:research-agent:read'. A two-part pattern such as
    'agents:read' covers the collection and every member."""
    if pattern == "agent_os:admin":
        return True
    p, s = pattern.split(":"), scope.split(":")
    if len(p) == 2 and len(s) == 3:
        p = [p[0], "*", p[1]]
    return len(p) == len(s) and all(a == "*" or a == b for a, b in zip(p, s))


class DictPolicyEngine(PolicyEngine):
    """Keep policy and assignments in memory for one local demonstration."""

    def __init__(self) -> None:
        self.policies: Dict[
            str, Dict[str, str]
        ] = {}  # role -> {scope: "allow" | "deny"}
        self.assignments: Dict[str, Set[str]] = {}  # subject -> {role}

    def set_role_scopes(self, role: str, entries) -> None:
        self.policies[role] = {scope: effect for scope, effect in entries}

    def add_scope(self, role: str, scope: str, effect: str = "allow") -> None:
        self.policies.setdefault(role, {})[scope] = effect

    def remove_scope(self, role: str, scope: str) -> None:
        self.policies.get(role, {}).pop(scope, None)

    def get_role_scopes(self, role: str):
        return list(self.policies.get(role, {}).items())

    def remove_role(self, role: str) -> None:
        self.policies.pop(role, None)
        for roles in self.assignments.values():
            roles.discard(role)

    def list_roles(self) -> List[str]:
        return sorted(self.policies)

    def assign(self, subject: str, role: str) -> None:
        self.assignments.setdefault(subject, set()).add(role)

    def unassign(self, subject: str, role: str) -> None:
        self.assignments.get(subject, set()).discard(role)

    def roles_of(self, subject: str) -> List[str]:
        return sorted(self.assignments.get(subject, ()))

    def subjects_of(self, role: str) -> List[str]:
        return sorted(s for s, roles in self.assignments.items() if role in roles)

    def _effective_roles(
        self, subject: Optional[str], roles: Optional[List[str]]
    ) -> List[str]:
        # A verified role claim takes precedence over assignments.
        return roles if roles is not None else self.roles_of(subject or "")

    def _decide(
        self, scope: str, subject: Optional[str], roles: Optional[List[str]]
    ) -> bool:
        allowed = False
        for role in self._effective_roles(subject, roles):
            for pattern, effect in self.policies.get(role, {}).items():
                if _matches(pattern, scope):
                    if effect == "deny":
                        return False  # deny overrides any allow
                    allowed = True
        return allowed

    def check_scope(self, scope: str, *, subject=None, roles=None) -> bool:
        return self._decide(scope, subject, roles)

    def check_resource(
        self, resource_type, resource_id, action, *, subject=None, roles=None
    ) -> bool:
        if not resource_type or not action:
            return True  # Let the route gate handle non-resource checks.
        scope = (
            f"{resource_type}:{resource_id}:{action}"
            if resource_id
            else f"{resource_type}:{action}"
        )
        return self._decide(scope, subject, roles)

    def _ids(self, resource_type, action, subject, roles, effect) -> Set[str]:
        ids = set()
        for role in self._effective_roles(subject, roles):
            for pattern, decision in self.policies.get(role, {}).items():
                if decision != effect:
                    continue
                if pattern == "agent_os:admin":
                    return {"*"}
                parts = pattern.split(":")
                if parts[0] != resource_type or (
                    action and parts[-1] not in (action, "*")
                ):
                    continue
                if len(parts) == 2:
                    return {"*"}
                if len(parts) == 3:
                    ids.add(parts[1])
        return ids

    def accessible_resource_ids(
        self, resource_type, action, *, subject=None, roles=None
    ) -> Set[str]:
        return self._ids(resource_type, action, subject, roles, "allow")

    def denied_resource_ids(
        self, resource_type, action, *, subject=None, roles=None
    ) -> Set[str]:
        return self._ids(resource_type, action, subject, roles, "deny")


def app(db: SqliteDb) -> FastAPI:
    authz = Authorization(
        db=db,
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=False,
        engine=DictPolicyEngine(),
        audit=True,
    )
    authz.define_role("admin", ["agent_os:admin"])
    authz.define_role("member", ["agents:*:read", "agents:*:run"])
    authz.define_role("viewer", ["agents:*:read"])
    authz.seed(admin="alice")
    authz.assign("bob", "member")
    authz.assign("carol", "viewer")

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
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db), host="127.0.0.1", port=7777)
