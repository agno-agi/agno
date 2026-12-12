"""Which agent user sends: resolved from the project's agent users when PhotonClient has none fixed."""

import json
from typing import Any

import httpx
import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")


from agno.tools.photon import PhotonTools
from tests.unit.tools.photon.http_mock import MockRouter
from tests.unit.tools.photon.support import (
    HUMAN,
    LINE,
    SPACE,
    ClientFactory,
    api_url,
    message_json,
    page,
    problem,
    resource_json,
    space_json,
    user_json,
)

OTHER_LINE = "pho_usr_other_line"
UNRESOLVED_HINT = "The project has no single agent user for this space."


def agent(user_id: str, platform: str = "imessage", resource_id: str | None = None) -> dict[str, Any]:
    return user_json(user_id, kind="agent", platform=platform, handle=f"{user_id}@example.com", resource_id=resource_id)


@pytest.fixture
def tools(make_client: ClientFactory) -> PhotonTools:
    return PhotonTools(make_client())


def test_sender_is_the_agent_user_in_the_space_across_user_pages(tools: PhotonTools, photon: MockRouter) -> None:
    photon.get(api_url(f"/spaces/{SPACE}")).respond(json=space_json(participant_ids=(LINE, HUMAN)))
    users = photon.get(api_url("/users")).mock(
        side_effect=[
            httpx.Response(200, json=page([agent(OTHER_LINE)], "p2")),
            httpx.Response(200, json=page([agent(LINE), user_json(HUMAN)])),
        ]
    )
    send = photon.post(api_url("/messages")).respond(202, json=message_json())

    assert "error" not in json.loads(tools.send_message(SPACE, text="hi"))

    assert [dict(call.request.url.params) for call in users.calls] == [
        {"platform": "imessage", "pageSize": "100"},
        {"platform": "imessage", "pageSize": "100", "pageToken": "p2"},
    ]
    assert json.loads(send.calls.last.request.content)["senderId"] == LINE


@pytest.mark.parametrize(
    "listed,refreshed,participants,sender,candidates,lists",
    [
        ([OTHER_LINE], [OTHER_LINE, LINE], (LINE, HUMAN), LINE, None, 2),
        ([LINE], [LINE], (HUMAN,), LINE, None, 2),
        ([], [], (HUMAN,), None, "none", 2),
        ([LINE, OTHER_LINE], None, (LINE, OTHER_LINE, HUMAN), None, f"{LINE}, {OTHER_LINE}", 1),
        ([LINE, OTHER_LINE], [LINE, OTHER_LINE], (HUMAN,), None, f"{LINE}, {OTHER_LINE}", 2),
    ],
    ids=[
        "line-added-since-the-list-was-read",
        "only-agent-user-though-not-in-the-space",
        "no-agent-user",
        "two-agent-users-in-the-space",
        "two-agent-users-outside-the-space",
    ],
)
def test_sender_rereads_agent_users_once_then_reports_the_candidates(
    tools: PhotonTools,
    photon: MockRouter,
    listed: list[str],
    refreshed: list[str] | None,
    participants: tuple[str, ...],
    sender: str | None,
    candidates: str | None,
    lists: int,
) -> None:
    photon.get(api_url(f"/spaces/{SPACE}")).respond(json=space_json(participant_ids=participants))
    pages = [listed] + ([refreshed] if refreshed is not None else [])
    users = photon.get(api_url("/users")).mock(
        side_effect=[httpx.Response(200, json=page([agent(user) for user in ids])) for ids in pages]
    )
    send = photon.post(api_url("/messages")).respond(202, json=message_json())

    result = json.loads(tools.send_message(SPACE, text="hi"))

    assert users.call_count == lists
    if sender is not None:
        assert "error" not in result
        assert json.loads(send.calls.last.request.content)["senderId"] == sender
    else:
        assert result["error"]["code"] == "SENDER_UNRESOLVED"
        assert result["error"]["message"].endswith(f"Candidates: {candidates}.")
        assert result["error"]["hint"].startswith(UNRESOLVED_HINT)
        assert not send.called


@pytest.mark.parametrize(
    "resources,participants,error",
    [
        (httpx.Response(200, json={"resources": [resource_json("dom_new")]}), [HUMAN, "pho_usr_new"], None),
        (
            problem(403, code="FORBIDDEN", title="Missing platforms:read"),
            None,
            "The project has 2 agent users on email: pho_usr_old, pho_usr_new.",
        ),
    ],
    ids=["released-domain-dropped", "without-platforms-read-every-agent-user-kept"],
)
def test_agent_users_on_released_resources_are_not_senders(
    tools: PhotonTools,
    photon: MockRouter,
    resources: httpx.Response,
    participants: list[str] | None,
    error: str | None,
) -> None:
    photon.get(api_url("/users")).respond(
        json=page(
            [
                agent("pho_usr_old", "email", resource_id="dom_old"),
                agent("pho_usr_new", "email", resource_id="dom_new"),
                user_json(HUMAN, platform="email", handle="bob@example.com"),
            ]
        )
    )
    active = photon.get(api_url("/platforms/resources")).mock(return_value=resources)
    create = photon.post(api_url("/spaces")).respond(json=space_json(platform="email"))

    result = json.loads(tools.create_or_get_space("email", [HUMAN]))

    assert dict(active.calls[0].request.url.params) == {"state": "active", "pageSize": "100"}
    if error is None:
        assert json.loads(create.calls.last.request.content)["participantIds"] == participants
    else:
        assert result["error"]["code"] == "SENDER_UNRESOLVED" and result["error"]["message"] == error
        assert not create.called


@pytest.mark.parametrize(
    "platform,participants",
    [("imessage", [LINE, HUMAN]), ("email", [HUMAN, LINE])],
    ids=["imessage-puts-the-line-first", "other-platforms-append-it"],
)
def test_new_space_includes_the_projects_agent_user(
    tools: PhotonTools, photon: MockRouter, platform: str, participants: list[str]
) -> None:
    photon.get(api_url("/users")).respond(json=page([agent(LINE, platform)]))
    created = space_json(participant_ids=tuple(participants), platform=platform)
    create = photon.post(api_url("/spaces")).respond(json=created)

    result = json.loads(tools.create_or_get_space(platform, [HUMAN, HUMAN]))  # type: ignore[arg-type]

    request = create.calls.last.request
    assert json.loads(request.content) == {"platform": platform, "participantIds": participants}
    assert request.headers["idempotency-key"]
    assert result == {
        "id": SPACE,
        "platform": platform,
        "kind": "direct",
        "participantIds": participants,
        "createdAt": created["createdAt"],
    }
