from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from agno.tools.flatverify import FlatverifyTools


def _mock_response(status_code: int, payload: dict, headers: dict | None = None) -> MagicMock:
    response = MagicMock(spec=httpx.Response)
    response.status_code = status_code
    response.headers = headers or {}
    response.json.return_value = payload
    response.text = json.dumps(payload)
    if status_code >= 400:
        request = httpx.Request("GET", "https://app.flatverify.com/api/v1/test")
        response.raise_for_status.side_effect = httpx.HTTPStatusError(
            f"HTTP {status_code}", request=request, response=response
        )
    else:
        response.raise_for_status.return_value = None
    return response


def test_initialization_registers_sync_and_async_tools():
    tools = FlatverifyTools(api_key="fv_secret_test", timeout=15.0)

    assert tools.name == "flatverify_tools"
    assert tools.timeout == 15.0
    assert set(tools.functions) == {
        "verify_email",
        "verify_emails",
        "get_job",
        "get_account",
    }
    assert set(tools.async_functions) == set(tools.functions)
    assert "fv_secret_test" not in repr(tools)


def test_initialization_reads_api_key_from_environment():
    with patch.dict("os.environ", {"FLATVERIFY_API_KEY": "fv_env_key"}):
        tools = FlatverifyTools()

    assert tools.api_key == "fv_env_key"
    assert "fv_env_key" not in repr(tools)


def test_enable_flags_and_all_override():
    partial = FlatverifyTools(api_key="fv_test", enable_verify_emails=False, enable_get_account=False)
    assert set(partial.functions) == {"verify_email", "get_job"}

    override = FlatverifyTools(api_key="fv_test", enable_verify_emails=False, enable_get_account=False, all=True)
    assert set(override.functions) == {"verify_email", "verify_emails", "get_job", "get_account"}


@patch("agno.tools.flatverify.httpx.Client")
def test_missing_api_key_returns_json_error_without_request(mock_client_class):
    with patch.dict("os.environ", {}, clear=True):
        tools = FlatverifyTools()

    result = json.loads(tools.verify_email("maya@example.com"))

    assert "error" in result
    mock_client_class.assert_not_called()


@patch("agno.tools.flatverify.httpx.Client")
def test_verify_email_posts_bearer_auth_and_returns_json_string(mock_client_class):
    payload = {
        "email": "maya@example.com",
        "status": "valid",
        "sub_status": "accepted",
        "disposable": False,
        "role": False,
        "free": False,
        "catch_all": False,
    }
    client = mock_client_class.return_value.__enter__.return_value
    client.request.return_value = _mock_response(200, payload)
    tools = FlatverifyTools(api_key="fv_live_123", base_url="https://example.test/api/v1/")

    raw = tools.verify_email(" maya@example.com ")

    assert isinstance(raw, str)
    assert json.loads(raw) == payload
    client.request.assert_called_once_with(
        "POST",
        "https://example.test/api/v1/verify",
        headers={"Authorization": "Bearer fv_live_123", "Content-Type": "application/json"},
        json={"email": "maya@example.com"},
    )


def test_invalid_inputs_return_json_errors():
    tools = FlatverifyTools(api_key="fv_live_123")

    assert "error" in json.loads(tools.verify_email("   "))
    assert "error" in json.loads(tools.verify_emails([]))
    assert "error" in json.loads(tools.get_job(""))


@patch("agno.tools.flatverify.time.sleep")
@patch("agno.tools.flatverify.httpx.Client")
def test_verify_emails_polls_until_done(mock_client_class, mock_sleep):
    client = mock_client_class.return_value.__enter__.return_value
    created = {"id": "job-1", "status": "queued", "total": 2, "processed": 0}
    running = {"id": "job-1", "status": "processing", "total": 2, "processed": 1}
    finished = {
        "id": "job-1",
        "status": "done",
        "total": 2,
        "processed": 2,
        "results": [{"email": "a@example.com", "status": "valid"}, {"email": "b@example.com", "status": "invalid"}],
    }
    client.request.side_effect = [
        _mock_response(202, created),
        _mock_response(200, running),
        _mock_response(200, finished),
    ]
    tools = FlatverifyTools(api_key="fv_live_123", wait_timeout=10.0, poll_interval=0.2)

    result = json.loads(tools.verify_emails(["a@example.com", "b@example.com"], name="Outbound List"))

    assert result == finished
    assert client.request.call_args_list[0].args == ("POST", "https://app.flatverify.com/api/v1/verify/bulk")
    assert client.request.call_args_list[0].kwargs["json"] == {
        "emails": ["a@example.com", "b@example.com"],
        "name": "Outbound List",
    }
    assert client.request.call_args_list[1].args == ("GET", "https://app.flatverify.com/api/v1/jobs/job-1")
    assert mock_sleep.call_count == 2


@patch("agno.tools.flatverify.time.sleep")
@patch("agno.tools.flatverify.time.monotonic")
@patch("agno.tools.flatverify.httpx.Client")
def test_verify_emails_returns_job_id_on_wait_timeout(mock_client_class, mock_monotonic, mock_sleep):
    client = mock_client_class.return_value.__enter__.return_value
    queued = {"id": "job-timeout", "status": "queued", "total": 2, "processed": 0}
    client.request.return_value = _mock_response(202, queued)
    mock_monotonic.side_effect = [0.0, 0.5, 1.5]
    tools = FlatverifyTools(api_key="fv_live_123", wait_timeout=1.0, poll_interval=0.5)

    result = json.loads(tools.verify_emails(["a@example.com"]))

    assert result == queued
    mock_sleep.assert_called_once_with(0.5)


@patch("agno.tools.flatverify.httpx.Client")
def test_get_job_and_get_account(mock_client_class):
    client = mock_client_class.return_value.__enter__.return_value
    job_payload = {"id": "job-9", "status": "done", "results": []}
    account_payload = {"plan": "Flat", "checks_per_minute": 25, "free_checks_left": 100}
    client.request.side_effect = [
        _mock_response(200, job_payload),
        _mock_response(200, account_payload),
    ]
    tools = FlatverifyTools(api_key="fv_live_123")

    assert json.loads(tools.get_job("job-9")) == job_payload
    assert json.loads(tools.get_account()) == account_payload
    assert client.request.call_args_list[0].args == ("GET", "https://app.flatverify.com/api/v1/jobs/job-9")
    assert client.request.call_args_list[1].args == ("GET", "https://app.flatverify.com/api/v1/account")


@patch("agno.tools.flatverify.time.sleep")
@patch("agno.tools.flatverify.httpx.Client")
def test_retries_429_and_503_capped_by_max_retry_wait(mock_client_class, mock_sleep):
    client = mock_client_class.return_value.__enter__.return_value
    client.request.side_effect = [
        _mock_response(429, {"error": {"code": "rate_limited"}}, headers={"Retry-After": "25"}),
        _mock_response(503, {"error": {"code": "unavailable"}}, headers={"Retry-After": "2"}),
        _mock_response(200, {"plan": "Flat Pro", "checks_per_minute": 50}),
    ]
    tools = FlatverifyTools(api_key="fv_live_123", max_retry_wait=5.0, max_retries=3)

    result = json.loads(tools.get_account())

    assert result == {"plan": "Flat Pro", "checks_per_minute": 50}
    assert [call.args[0] for call in mock_sleep.call_args_list] == [5.0, 2.0]


@patch("agno.tools.flatverify.httpx.Client")
def test_http_and_request_errors_return_json_without_raising(mock_client_class):
    client = mock_client_class.return_value.__enter__.return_value
    client.request.return_value = _mock_response(401, {"error": {"code": "unauthorized", "message": "Invalid key"}})
    tools = FlatverifyTools(api_key="fv_bad_key")

    err_result = json.loads(tools.get_account())
    assert err_result == {
        "error": "Flatverify API request failed",
        "status_code": 401,
        "detail": {"code": "unauthorized", "message": "Invalid key"},
    }
    assert "fv_bad_key" not in json.dumps(err_result)

    client.request.side_effect = httpx.ConnectError("connection failed")
    req_err = json.loads(tools.verify_email("maya@example.com"))
    assert req_err["error"] == "Flatverify API request failed"
    assert "connection failed" in req_err["detail"]


@pytest.mark.asyncio
@patch("agno.tools.flatverify.asyncio.sleep", new_callable=AsyncMock)
@patch("agno.tools.flatverify.httpx.AsyncClient")
async def test_async_tools_and_retries(mock_async_client_class, mock_async_sleep):
    client = mock_async_client_class.return_value.__aenter__.return_value
    verify_payload = {"email": "maya@example.com", "status": "valid"}
    created = {"id": "job-async", "status": "queued"}
    done = {"id": "job-async", "status": "done", "results": [verify_payload]}
    account_payload = {"plan": "Unlimited", "checks_per_minute": 150}

    client.request = AsyncMock(
        side_effect=[
            _mock_response(429, {"error": "rate_limited"}, headers={"Retry-After": "12"}),
            _mock_response(200, verify_payload),
            _mock_response(202, created),
            _mock_response(200, done),
            _mock_response(200, done),
            _mock_response(200, account_payload),
        ]
    )
    tools = FlatverifyTools(api_key="fv_async_key", wait_timeout=5.0, poll_interval=0.1, max_retry_wait=4.0)

    assert json.loads(await tools.averify_email("maya@example.com")) == verify_payload
    assert json.loads(await tools.averify_emails(["maya@example.com"])) == done
    assert json.loads(await tools.aget_job("job-async")) == done
    assert json.loads(await tools.aget_account()) == account_payload
    assert [call.args[0] for call in mock_async_sleep.call_args_list] == [4.0, 0.1]
