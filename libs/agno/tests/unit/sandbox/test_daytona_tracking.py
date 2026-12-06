"""The Daytona provider's side of unconfirmed-create recovery, over a fake service; no SDK, network or credential."""

import pytest
from daytona_fakes import DaytonaTimeoutError, FakeService
from test_daytona import provider

from agno.sandbox.base import Sandbox, SandboxCreateNotSent, SandboxError
from agno.sandbox.daytona import DaytonaSandbox

KEY = "secret-api-key"


def tracked(service=None, **kwargs):
    kwargs.setdefault("target", "us")
    kwargs.setdefault("api_key", KEY)
    return provider(service, **kwargs)


def test_only_daytona_opts_in_to_create_tracking():
    assert DaytonaSandbox.track_unconfirmed_create is True
    assert Sandbox.track_unconfirmed_create is False


@pytest.mark.asyncio
async def test_scope_names_account_and_region_and_no_credential():
    service = FakeService()
    scope = await tracked(service, api_url="https://example.invalid/api").ascope()
    assert set(scope) == {"namespace", "endpoint", "organization", "target"}
    assert scope["organization"] == "org-1" and scope["target"] == "us" and scope["namespace"] == "default"
    assert "example.invalid" not in scope["endpoint"] and KEY not in str(scope)


@pytest.mark.asyncio
async def test_scope_needs_an_explicit_region_and_asks_the_service_nothing_without_one():
    service = FakeService()
    with pytest.raises(SandboxError, match="target"):
        await provider(service).ascope()
    assert service.count("current_key") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("organization", [None, ""])
async def test_scope_refuses_an_account_without_an_organization(organization):
    service = FakeService()
    service.organization_id = organization
    with pytest.raises(SandboxError, match="organization"):
        await tracked(service).ascope()


@pytest.mark.asyncio
async def test_scope_failure_is_a_sandbox_error_without_the_service_message():
    service = FakeService()
    service.fail("current_key", RuntimeError("token " + KEY + " rejected"))
    with pytest.raises(SandboxError) as raised:
        await tracked(service).ascope()
    assert KEY not in str(raised.value)


@pytest.mark.asyncio
async def test_the_attempt_token_travels_in_the_creation_labels():
    service = FakeService()
    handle = await tracked(service).acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    (sandbox,) = service.sandboxes.values()
    assert sandbox.labels["agno_attempt"] == "token-1" and sandbox.id == handle.provider_ref
    assert KEY not in str(sandbox.labels)


@pytest.mark.asyncio
async def test_a_create_without_a_token_adds_no_attempt_label():
    service = FakeService()
    await tracked(service).acreate("session", agent_id="agent", generation=3)
    (sandbox,) = service.sandboxes.values()
    assert "agno_attempt" not in sandbox.labels


@pytest.mark.asyncio
async def test_ownership_lookup_finds_only_the_attempts_own_resource_and_changes_nothing():
    service = FakeService()
    daytona = tracked(service)
    lookup = dict(agent_id="agent", generation=3, attempt_token="token-1")
    assert await daytona.afind_owned("session", **lookup) is None
    created = await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    before = len(service.calls)
    found = await daytona.afind_owned("session", **lookup)
    assert found == created
    assert {call[0] for call in service.calls[before:]} <= {"get", "current_key"}


@pytest.mark.asyncio
async def test_ownership_lookup_refuses_a_resource_of_another_attempt():
    service = FakeService()
    daytona = tracked(service)
    await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    with pytest.raises(SandboxError, match="another attempt"):
        await daytona.afind_owned("session", agent_id="agent", generation=3, attempt_token="token-2")


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["organization_id", "target"])
async def test_ownership_lookup_refuses_a_resource_from_another_account_or_region(field):
    service = FakeService()
    daytona = tracked(service)
    await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    (sandbox,) = service.sandboxes.values()
    setattr(sandbox, field, "elsewhere")
    with pytest.raises(SandboxError, match="another account or region"):
        await daytona.afind_owned("session", agent_id="agent", generation=3, attempt_token="token-1")


@pytest.mark.asyncio
async def test_a_tracked_create_never_adopts_a_same_name_resource_of_another_attempt():
    service = FakeService()
    daytona = tracked(service)
    await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    with pytest.raises(SandboxError, match="another attempt"):
        await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-2")
    assert service.count("create") == 1


@pytest.mark.asyncio
async def test_confirmed_removal_releases_the_in_memory_reservation_so_a_new_create_can_run():
    service = FakeService()
    daytona = tracked(service)
    service.fail("create", DaytonaTimeoutError("lost reply"))
    with pytest.raises(SandboxError, match="outcome is unknown"):
        await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    with pytest.raises(SandboxError, match="outcome is unknown|unresolved|another attempt"):
        await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-2")
    owned = await daytona.afind_owned("session", agent_id="agent", generation=3, attempt_token="token-1")
    await daytona.adestroy(owned)
    assert not service.sandboxes
    await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-2")
    assert service.created == 2


@pytest.mark.asyncio
async def test_request_replay_stays_disabled_on_the_clients():
    daytona = tracked()
    await daytona.ascope()
    client = daytona._get_client()
    for api in (client._api_client, client._toolbox_api_client):
        assert api.configuration.retries == 0


@pytest.mark.asyncio
async def test_a_lookup_failure_before_the_create_is_reported_as_not_sent_and_releases_the_reservation():
    service = FakeService()
    daytona = tracked(service)
    service.fail("get", RuntimeError("synthetic lookup failure"))
    with pytest.raises(SandboxCreateNotSent):
        await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    assert service.count("create") == 0
    await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    assert service.count("create") == 1


@pytest.mark.asyncio
async def test_a_create_whose_outcome_is_unknown_is_not_reported_as_not_sent():
    service = FakeService()
    service.fail("create", DaytonaTimeoutError("lost reply"))
    with pytest.raises(SandboxError, match="outcome is unknown") as raised:
        await tracked(service).acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    assert not isinstance(raised.value, SandboxCreateNotSent)


def report_elsewhere(service, field):
    """Make every sandbox the service creates report a different organization or region than the credentials."""
    create = service.create

    def create_elsewhere(params, *, timeout=60):
        sandbox = create(params, timeout=timeout)
        setattr(sandbox, field, "elsewhere")
        return sandbox

    service.create = create_elsewhere


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["organization_id", "target"])
async def test_a_created_resource_reported_in_another_account_or_region_is_not_trusted_or_destroyed(field):
    service = FakeService()
    report_elsewhere(service, field)
    with pytest.raises(SandboxError, match="another account or region"):
        await tracked(service).acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    # It is not provably ours to remove, so it is left for the operator rather than deleted.
    assert service.count("delete") == 0 and len(service.sandboxes) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("organization", [None, ""])
async def test_a_created_resource_is_not_trusted_when_the_account_identity_is_missing(organization):
    service = FakeService()
    daytona = tracked(service)
    service.organization_id = organization
    with pytest.raises(SandboxError, match="organization"):
        await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    assert service.count("delete") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["organization_id", "target"])
async def test_an_existing_resource_of_this_attempt_in_another_account_or_region_is_not_adopted(field):
    service = FakeService()
    daytona = tracked(service)
    await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    (sandbox,) = service.sandboxes.values()
    setattr(sandbox, field, "elsewhere")
    with pytest.raises(SandboxError, match="another account or region"):
        await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    assert service.count("create") == 1 and service.count("delete") == 0


@pytest.mark.asyncio
async def test_an_existing_resource_of_this_attempt_in_the_verified_account_and_region_is_still_adopted():
    service = FakeService()
    daytona = tracked(service)
    first = await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    again = await daytona.acreate("session", agent_id="agent", generation=3, attempt_token="token-1")
    assert again == first and service.count("create") == 1
