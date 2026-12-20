"""The SDK surface the Daytona provider reaches into; offline, skipped when the SDK is not installed."""

import inspect

import pytest

daytona = pytest.importorskip("daytona")
api_client = pytest.importorskip("daytona_api_client")


def test_the_current_key_call_and_its_organization_field_exist():
    parameters = inspect.signature(api_client.ApiKeysApi.get_current_api_key).parameters
    assert "_request_timeout" in parameters
    assert "organization_id" in api_client.ApiKeyList.model_fields


def test_sandbox_objects_carry_the_organization_and_region():
    fields = api_client.Sandbox.model_fields
    assert {"organization_id", "target"} <= set(fields)


def test_create_parameters_accept_the_values_the_provider_sends():
    fields = daytona.CreateSandboxFromSnapshotParams.model_fields
    sent = {
        "name",
        "snapshot",
        "os_user",
        "env_vars",
        "labels",
        "public",
        "network_block_all",
        "auto_stop_interval",
        "auto_pause_interval",
        "auto_delete_interval",
        "ttl_minutes",
    }
    assert sent <= set(fields)


def test_the_exceptions_the_provider_distinguishes_exist():
    for name in (
        "DaytonaNotFoundError",
        "DaytonaBadRequestError",
        "DaytonaAuthenticationError",
        "DaytonaForbiddenError",
        "DaytonaUnprocessableEntityError",
        "DaytonaRateLimitError",
    ):
        assert hasattr(daytona, name), name


class _Files:
    """Records the cancel token the provider passes, the way the real streaming file API receives it."""

    def __init__(self):
        self.cancel = None

    def download_file_stream(self, path, timeout, on_progress, cancel_event):
        self.cancel = cancel_event
        return (chunk for chunk in [b"reply"])

    def upload_file_stream(self, stream, remote, timeout, on_progress, cancel_event):
        self.cancel = cancel_event


def test_the_sdks_cancel_token_type_cannot_be_instantiated_so_the_provider_must_not_build_one():
    # The SDK declares a structural type; its streaming calls take any object with set() and is_set().
    with pytest.raises(TypeError):
        daytona.CancelEvent()


def test_downloading_a_reply_passes_a_usable_cancel_token_to_the_real_sdk_types():
    from agno.sandbox.daytona import DaytonaSandbox

    files = _Files()
    sandbox = type("Sandbox", (), {"fs": files})()
    assert DaytonaSandbox("snapshot")._download(sandbox, "/reply", 100) == b"reply"
    assert callable(files.cancel.set) and callable(files.cancel.is_set)


@pytest.mark.asyncio
async def test_uploading_an_archive_passes_a_usable_cancel_token_to_the_real_sdk_types(tmp_path):
    from agno.sandbox.daytona import DaytonaSandbox
    from agno.sandbox.daytona.transfer import DaytonaCheckpointTransfer

    files = _Files()
    sandbox = type("Sandbox", (), {"fs": files})()
    source = tmp_path / "archive.tar"
    source.write_bytes(b"data")
    transfer = DaytonaCheckpointTransfer.__new__(DaytonaCheckpointTransfer)
    transfer.provider = DaytonaSandbox("snapshot")
    await transfer._send(sandbox, source, "/remote.tar")
    assert callable(files.cancel.set) and callable(files.cancel.is_set)
