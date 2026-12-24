"""PhotonTools: the request each tool makes, what the model sees, and the error results it gets back."""

import json
import re
from typing import Any, cast, get_args

import httpx
import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")

from photon_api.v2026_07_01.generated.models import Platform as SdkPlatform

from agno.tools.photon import PhotonTools
from agno.tools.photon.models import EmailOptions, Platform, TelegramOptions
from tests.unit.tools.photon.http_mock import MockRouter
from tests.unit.tools.photon.support import (
    API_KEY,
    API_VERSION,
    HUMAN,
    LINE,
    NOW,
    SPACE,
    ClientFactory,
    api_url,
    attachment_json,
    message_json,
    page,
    problem,
    space_json,
    typing_json,
    user_json,
)

HANDLE = "+15551112222"
SENT_TEXT = {"type": "text", "text": "hi", "format": "plain"}


@pytest.fixture
def tools(make_client: ClientFactory) -> PhotonTools:
    """Every tool, sending as a fixed agent user so no request resolves the sender."""
    return PhotonTools(make_client(agent_user_id=LINE), include_tools=PhotonTools.ALL_TOOLS)


@pytest.mark.parametrize(
    "tool,arguments,method,path,query,body,idempotent,status,response",
    [
        (
            "create_or_get_user",
            {"platform": "imessage", "handle": HANDLE},
            "POST",
            "/users",
            {},
            {"platform": "imessage", "handle": HANDLE},
            False,
            200,
            user_json(HUMAN),
        ),
        ("get_user", {"user_id": HUMAN}, "GET", f"/users/{HUMAN}", {}, None, False, 200, user_json(HUMAN)),
        ("get_space", {"space_id": SPACE}, "GET", f"/spaces/{SPACE}", {}, None, False, 200, space_json()),
        (
            "list_spaces",
            {"participant_handle": HANDLE, "page_size": 5},
            "GET",
            "/spaces",
            {"participantHandle": HANDLE, "pageSize": "5"},
            None,
            False,
            200,
            page([space_json()]),
        ),
        (
            "get_message",
            {"message_id": "pho_msg_1"},
            "GET",
            "/messages/pho_msg_1",
            {},
            None,
            False,
            200,
            message_json(),
        ),
        (
            "list_messages",
            {"direction": "received"},
            "GET",
            "/messages",
            {"direction": "received"},
            None,
            False,
            200,
            page([message_json()]),
        ),
        (
            "list_messages",
            {"space_id": SPACE},
            "GET",
            "/messages",
            {"spaceId": SPACE, "perspectiveUserId": LINE},
            None,
            False,
            200,
            page([]),
        ),
        (
            "get_attachment",
            {"attachment_id": "pho_att_1"},
            "GET",
            "/attachments/pho_att_1",
            {},
            None,
            False,
            200,
            attachment_json(),
        ),
        (
            "set_space_typing",
            {"space_id": SPACE, "typing": False},
            "POST",
            "/messages",
            {},
            {"spaceId": SPACE, "senderId": LINE, "content": {"type": "typing", "active": False}},
            True,
            202,
            typing_json(False),
        ),
        (
            "send_message",
            {"space_id": SPACE, "text": "hi"},
            "POST",
            "/messages",
            {},
            {"spaceId": SPACE, "senderId": LINE, "content": SENT_TEXT},
            True,
            202,
            message_json(),
        ),
    ],
)
def test_tool_makes_one_photon_request(
    tools: PhotonTools,
    photon: MockRouter,
    tool: str,
    arguments: dict[str, Any],
    method: str,
    path: str,
    query: dict[str, str],
    body: dict[str, Any] | None,
    idempotent: bool,
    status: int,
    response: dict[str, Any],
) -> None:
    route = photon.route(method, api_url(path)).respond(status, json=response)

    result = json.loads(getattr(tools, tool)(**arguments))

    assert "error" not in result
    assert route.call_count == len(photon.calls) == 1
    request = route.calls.last.request
    assert dict(request.url.params) == query
    assert (json.loads(request.content) if request.content else None) == body
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    assert request.headers["photon-version"] == API_VERSION
    assert bool(request.headers.get("idempotency-key")) is idempotent


def test_a_read_receipt_on_imessage_marks_the_conversation_read(tools: PhotonTools, photon: MockRouter) -> None:
    photon.get(api_url("/messages/pho_msg_1")).respond(json=message_json("pho_msg_1", sender_id=HUMAN))
    reads = photon.post(api_url(f"/spaces/{SPACE}/read")).respond(202)

    assert json.loads(tools.mark_message_read("pho_msg_1")) == {"messageId": "pho_msg_1", "read": True}

    request = reads.calls.last.request
    assert dict(request.url.params) == {"actorId": LINE}
    assert request.headers.get("idempotency-key")


def test_a_whatsapp_read_receipt_uses_the_space_of_the_selected_message(tools: PhotonTools, photon: MockRouter) -> None:
    message = photon.get(api_url("/messages/pho_msg_1")).respond(
        json=message_json("pho_msg_1", sender_id=HUMAN, platform="whatsapp")
    )
    reads = photon.post(api_url(f"/spaces/{SPACE}/read")).respond(202)
    sends = photon.post(api_url("/messages")).respond(202)

    assert json.loads(tools.mark_message_read("pho_msg_1")) == {"messageId": "pho_msg_1", "read": True}
    assert message.call_count == reads.call_count == 1
    assert sends.call_count == 0
    request = reads.calls.last.request
    assert dict(request.url.params) == {"actorId": LINE}
    assert request.content == b""
    assert request.headers["photon-version"] == API_VERSION
    assert request.headers.get("idempotency-key")


def test_get_space_shows_participants_as_they_are_now(tools: PhotonTools, photon: MockRouter) -> None:
    photon.get(api_url(f"/spaces/{SPACE}")).mock(
        side_effect=[
            httpx.Response(200, json=space_json(participant_ids=(LINE, HUMAN, "pho_usr_other"))),
            httpx.Response(200, json=space_json(participant_ids=(LINE, HUMAN))),
        ]
    )

    participants = [json.loads(tools.get_space(SPACE))["participantIds"] for _ in range(2)]

    assert participants == [[LINE, HUMAN, "pho_usr_other"], [LINE, HUMAN]]


@pytest.mark.parametrize("registry", ["functions", "async_functions"])
def test_send_message_shows_the_model_only_its_own_arguments(tools: PhotonTools, registry: str) -> None:
    function = getattr(tools, registry)["send_message"]
    function.process_entrypoint()

    assert function.parameters["required"] == ["space_id"]
    assert set(function.parameters["properties"]) == {
        "space_id",
        "text",
        "attachments",
        "format",
        "parent_message_id",
        "email",
        "telegram",
    }


@pytest.mark.parametrize(
    "selection,enabled",
    [
        ({}, set(PhotonTools.DEFAULT_TOOLS)),
        ({"include_tools": ["get_user", "send_message"]}, {"get_user", "send_message"}),
        ({"exclude_tools": ["list_messages"]}, set(PhotonTools.DEFAULT_TOOLS) - {"list_messages"}),
    ],
)
def test_tool_selection_and_instructions_agree(
    make_client: ClientFactory, selection: dict[str, Any], enabled: set[str]
) -> None:
    tools = PhotonTools(make_client(), **selection)

    assert set(tools.functions) == set(tools.async_functions) == enabled
    instructions = tools.instructions or ""
    mentioned = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", instructions)) & set(PhotonTools.ALL_TOOLS)
    assert instructions and tools.add_instructions is True
    assert mentioned <= enabled
    assert ("list_messages" in mentioned) is ("list_messages" in enabled)


def test_platform_names_are_photon_platforms() -> None:
    sdk_literal = get_args(SdkPlatform.model_fields["root"].annotation)[0]
    assert set(get_args(Platform)) <= set(get_args(sdk_literal))


@pytest.mark.parametrize(
    "tool,arguments,path,response,expected",
    [
        (
            "list_messages",
            {},
            "/messages",
            page(
                [
                    message_json("pho_msg_typing", content={"type": "typing", "active": True}),
                    message_json("pho_msg_1", sender_id=HUMAN),
                    message_json("pho_msg_read", content={"type": "message.read"}),
                ],
                "next",
            ),
            {
                "items": [
                    {
                        "id": "pho_msg_1",
                        "platform": "imessage",
                        "status": "accepted",
                        "spaceId": SPACE,
                        "sentBy": {"id": HUMAN, "handle": HANDLE, "kind": "human"},
                        "content": SENT_TEXT,
                        "createdAt": NOW,
                    }
                ],
                "nextPageToken": "next",
            },
        ),
        (
            "get_message",
            {"message_id": "pho_msg_1"},
            "/messages/pho_msg_1",
            message_json("pho_msg_1", receiver_id=HUMAN),
            {
                "id": "pho_msg_1",
                "platform": "imessage",
                "status": "accepted",
                "spaceId": SPACE,
                "sentBy": {"id": LINE, "handle": HANDLE, "kind": "agent"},
                "receivedBy": {"id": HUMAN, "handle": HANDLE, "kind": "human"},
                "content": SENT_TEXT,
                "createdAt": NOW,
                "timestamps": {"acceptedAt": NOW, "dispatchedAt": NOW},
                "updatedAt": NOW,
            },
        ),
    ],
    ids=["list-drops-typing-and-read-records", "get-adds-delivery-detail"],
)
def test_messages_are_projected_for_the_model(
    tools: PhotonTools,
    photon: MockRouter,
    tool: str,
    arguments: dict[str, Any],
    path: str,
    response: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    photon.get(api_url(path)).respond(json=response)

    assert json.loads(getattr(tools, tool)(**arguments)) == expected


@pytest.mark.parametrize(
    "tool,arguments,method,path,response,expected",
    [
        (
            "get_message",
            {"message_id": "pho_msg_1"},
            "GET",
            "/messages/pho_msg_1",
            problem(
                422,
                "pho_req_1",
                code="VALIDATION_FAILED",
                title="Request Validation Failed",
                issues=[{"message": "The id is malformed."}],
            ),
            {
                "code": "VALIDATION_FAILED",
                "message": "Request Validation Failed: The id is malformed.",
                "status": 422,
                "request_id": "pho_req_1",
            },
        ),
        (
            "get_message",
            {"message_id": "pho_msg_1"},
            "GET",
            "/messages/pho_msg_1",
            problem(404, code="MESSAGE_NOT_FOUND", detail="No message pho_msg_1."),
            {
                "code": "MESSAGE_NOT_FOUND",
                "message": "No message pho_msg_1.",
                "hint": "Check the id. Ids come from earlier tool results or the inbound message context.",
                "status": 404,
            },
        ),
        (
            "send_message",
            {"space_id": SPACE, "text": "hi"},
            "POST",
            "/messages",
            problem(
                409, code="SPACE_NOT_SENDABLE", title="Not sendable", remediation={"action": "Wait for their message."}
            ),
            {"code": "SPACE_NOT_SENDABLE", "message": "Not sendable", "hint": "Wait for their message.", "status": 409},
        ),
        (
            "get_message",
            {"message_id": "pho_msg_1"},
            "GET",
            "/messages/pho_msg_1",
            problem(
                410,
                code="RETIRED_API_VERSION",
                title="Retired API Version",
                detail="The requested version has retired.",
                supportedVersions=["2027-01-15", "2027-06-01"],
            ),
            {
                "code": "RETIRED_API_VERSION",
                "message": "The requested version has retired.",
                "hint": (
                    "Photon supports the API dates 2027-01-15, 2027-06-01. "
                    "Pass one as PhotonClient(api_version=...) or PHOTON_API_VERSION."
                ),
                "status": 410,
            },
        ),
        (
            "get_message",
            {"message_id": "pho_msg_1"},
            "GET",
            "/messages/pho_msg_1",
            httpx.Response(500, text="upstream exploded"),
            {"code": "HTTP_500", "message": "Photon API returned HTTP 500", "status": 500},
        ),
        (
            "get_message",
            {"message_id": "pho_msg_1"},
            "GET",
            "/messages/pho_msg_1",
            httpx.Response(200, json={"unexpected": True}, headers={"x-request-id": "pho_req_2"}),
            {
                "code": "RESPONSE_INVALID",
                "message": "Invalid response for getMessage",
                "hint": (
                    "Photon answered in a shape this package does not understand. The request may have "
                    "succeeded; read the result before retrying, and upgrade agno."
                ),
                "request_id": "pho_req_2",
            },
        ),
        (
            "create_or_get_user",
            {"platform": "imessage", "handle": HANDLE},
            "POST",
            "/users",
            httpx.ConnectError("connection refused"),
            {"code": "TRANSPORT_ERROR", "message": "Photon request failed"},
        ),
    ],
    ids=[
        "issues",
        "not-found-hint",
        "server-remediation",
        "retired-api-date",
        "non-json-body",
        "invalid-response",
        "transport",
    ],
)
def test_failures_become_error_results(
    tools: PhotonTools,
    photon: MockRouter,
    tool: str,
    arguments: dict[str, Any],
    method: str,
    path: str,
    response: httpx.Response | Exception,
    expected: dict[str, Any],
) -> None:
    photon.route(method, api_url(path)).mock(side_effect=[response])

    result = getattr(tools, tool)(**arguments)

    assert json.loads(result) == {"error": expected}
    assert API_KEY not in result


def test_photon_remediation_action_is_the_hint(tools: PhotonTools, photon: MockRouter) -> None:
    remediation = {"action": "Retry later.", "documentation": "https://photon.codes/docs/problems/upstream-unavailable"}
    body = {"code": "UPSTREAM_UNAVAILABLE", "status": 503, "title": "Upstream Unavailable", "remediation": remediation}
    route = photon.get(api_url("/messages/pho_msg_1")).respond(
        503, json=body, headers={"content-type": "application/problem+json", "retry-after": "0"}
    )

    error = json.loads(tools.get_message("pho_msg_1"))["error"]

    assert error == {
        "code": "UPSTREAM_UNAVAILABLE",
        "message": "Upstream Unavailable",
        "hint": "Retry later.",
        "status": 503,
    }
    assert route.call_count == 3


def test_arguments_photon_rejects_are_invalid_input_without_a_request(tools: PhotonTools, photon: MockRouter) -> None:
    error = json.loads(tools.list_spaces(page_size=cast(int, "many")))["error"]

    assert error["code"] == "INVALID_INPUT"
    assert error["message"].startswith("The arguments do not match the Photon API")
    assert error["hint"] == "Fix the arguments and call the tool again."
    assert not photon.calls


@pytest.mark.parametrize(
    "arguments,remediation,hint",
    [
        ({"platform": "imessage"}, None, "With space_id, omit platform, created_since, and created_before."),
        ({"page_token": "stale"}, {"action": "Start again without page_token."}, "Start again without page_token."),
    ],
)
def test_rejected_space_filters_get_a_hint_in_tool_terms(
    tools: PhotonTools,
    photon: MockRouter,
    arguments: dict[str, str],
    remediation: dict[str, str] | None,
    hint: str,
) -> None:
    body: dict[str, Any] = {"code": "VALIDATION_FAILED", "title": "Request Validation Failed"}
    if remediation:
        body["remediation"] = remediation
    photon.get(api_url("/messages")).mock(return_value=problem(422, **body))

    error = json.loads(tools.list_messages(space_id=SPACE, **arguments))["error"]  # type: ignore[arg-type]

    assert error["hint"] == hint


@pytest.mark.parametrize(
    "options,expected",
    [
        (
            {"email": EmailOptions(subject="Hello", cc=["cc@example.com"], bcc=[], reply_to=["replies@example.com"])},
            {
                "email": {
                    "subject": "Hello",
                    "cc": [{"address": "cc@example.com"}],
                    "replyTo": [{"address": "replies@example.com"}],
                }
            },
        ),
        (
            {"telegram": TelegramOptions(rich_message=False, send_as="file")},
            {"telegram": {"richMessage": False, "sendAs": "file"}},
        ),
        ({"email": EmailOptions(), "telegram": TelegramOptions()}, {}),
    ],
    ids=["email", "telegram", "unset-options-are-omitted"],
)
def test_channel_options_reach_photon_in_its_field_names(
    tools: PhotonTools, photon: MockRouter, options: dict[str, Any], expected: dict[str, Any]
) -> None:
    send = photon.post(api_url("/messages")).respond(202, json=message_json())

    assert "error" not in json.loads(tools.send_message(SPACE, text="hi", **options))

    body = json.loads(send.calls.last.request.content)
    assert {key: body[key] for key in ("email", "telegram") if key in body} == expected
