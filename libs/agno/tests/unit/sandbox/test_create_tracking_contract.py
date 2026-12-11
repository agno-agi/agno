from typing import Dict, Mapping, Optional

import pytest

from agno.sandbox.base import Sandbox, SandboxHandle


class LegacySandbox(Sandbox):
    def __init__(self):
        self.calls = []

    async def acreate(self, session_id, *, agent_id=None, generation=1, env=None):
        self.calls.append((session_id, agent_id, generation, env))
        return SandboxHandle("ref", "name", agent_id, session_id, generation, "running", "digest")

    async def aget(self, provider_ref):
        raise AssertionError("No provider lookup expected")

    async def aexec(self, handle, argv, *, timeout=60, max_output_bytes=1_048_576, stdin=b""):
        raise AssertionError("No provider execution expected")

    async def astop(self, handle):
        raise AssertionError("No provider stop expected")

    async def adestroy(self, handle):
        raise AssertionError("No provider destroy expected")


class TrackedSandbox(LegacySandbox):
    track_unconfirmed_create = True

    async def acreate(
        self,
        session_id: str,
        *,
        agent_id: Optional[str] = None,
        generation: int = 1,
        env: Optional[Mapping[str, str]] = None,
        attempt_token: Optional[str] = None,
    ) -> SandboxHandle:
        self.token = attempt_token
        return await super().acreate(session_id, agent_id=agent_id, generation=generation, env=env)

    async def ascope(self) -> Dict[str, str]:
        self.calls.append("scope")
        return {"organization": "test-organization", "region": "test-region"}

    async def afind_owned(
        self, session_id: str, *, agent_id: str, generation: int, attempt_token: str
    ) -> Optional[SandboxHandle]:
        self.calls.append((session_id, agent_id, generation, attempt_token))
        return None


def test_existing_provider_does_not_opt_into_tracking():
    provider = LegacySandbox()
    assert provider.track_unconfirmed_create is False
    assert provider.calls == []


@pytest.mark.parametrize("kwargs", [{}, {"attempt_token": None}])
def test_create_wrapper_preserves_existing_provider_signature(kwargs):
    provider = LegacySandbox()
    handle = provider.create("session", agent_id="agent", generation=2, env={"A": "b"}, **kwargs)
    assert handle.provider_ref == "ref"
    assert provider.calls == [("session", "agent", 2, {"A": "b"})]


def test_create_wrapper_forwards_supplied_attempt_token():
    provider = TrackedSandbox()
    handle = provider.create("session", agent_id="agent", generation=2, attempt_token="attempt")
    assert provider.token == "attempt"
    assert handle.session_id == "session"


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
async def test_scope_and_owned_lookup_have_sync_async_parity(sync):
    provider = TrackedSandbox()
    scope = provider.scope() if sync else await provider.ascope()
    assert scope == {"organization": "test-organization", "region": "test-region"}
    kwargs = {"agent_id": "agent", "generation": 7, "attempt_token": "attempt"}
    handle = provider.find_owned("session", **kwargs) if sync else await provider.afind_owned("session", **kwargs)
    assert handle is None
    assert provider.calls == ["scope", ("session", "agent", 7, "attempt")]


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
async def test_unsupported_provider_refuses_scope_and_owned_lookup_without_side_effects(sync):
    provider = LegacySandbox()
    with pytest.raises(NotImplementedError, match="scope"):
        if sync:
            provider.scope()
        else:
            await provider.ascope()
    with pytest.raises(NotImplementedError, match="ownership"):
        if sync:
            provider.find_owned("session", agent_id="agent", generation=1, attempt_token="attempt")
        else:
            await provider.afind_owned("session", agent_id="agent", generation=1, attempt_token="attempt")
    assert provider.calls == []
