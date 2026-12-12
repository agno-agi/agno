"""PhotonTools called inside a run the responder started: they reply as the line that received the
message, with idempotency keys derived from the event, and their reply replaces the automatic one."""

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")


from agno.agent import Agent, RemoteAgent
from agno.run.base import RunContext
from agno.team import Team
from agno.tools.photon import Disposition, PhotonEvent, PhotonResponder, PhotonTools
from agno.tools.photon.models import EmailOptions
from agno.workflow import Step, Workflow
from tests.unit.tools.photon.http_mock import MockRouter, Route
from tests.unit.tools.photon.support import (
    HUMAN,
    LINE,
    SPACE,
    ClientFactory,
    FakeEntity,
    RunResult,
    ScriptedModel,
    api_url,
    attachment_json,
    event_json,
    message_json,
    page,
)

FIXED = "pho_usr_fixed"


def inbound() -> PhotonEvent:
    return PhotonEvent.from_api(event_json())


@pytest.fixture
def sends(photon: MockRouter) -> Route:
    return photon.post(api_url("/messages")).respond(202, json=message_json())


def sent(route: Route) -> list[tuple[str, str, str]]:
    """Text, sender, and idempotency key of each send."""
    result = []
    for call in route.calls:
        body = json.loads(call.request.content)
        if body["content"]["type"] in {"typing", "message.read"}:
            continue
        text = body["content"].get("text") or body["content"]["type"]
        result.append((text, body["senderId"], call.request.headers["idempotency-key"]))
    return result


async def test_tool_calls_in_the_run_act_as_the_receiving_line_and_replace_the_answer(
    make_client: ClientFactory, photon: MockRouter, sends: Route
) -> None:
    client = make_client()
    tools = PhotonTools(client, include_tools=PhotonTools.ALL_TOOLS)
    messages = photon.get(api_url("/messages")).respond(json=page([]))
    photon.get(api_url("/messages/pho_msg_9")).respond(json=message_json("pho_msg_9", sender_id=HUMAN))
    reads = photon.post(api_url(f"/spaces/{SPACE}/read")).respond(202)

    async def reply_with_tools(run: dict[str, Any]) -> None:
        for run_id in ("member-1", "member-1", "member-2"):
            context = RunContext(run_id=run_id, session_id=SPACE)
            assert "error" not in json.loads(await tools.asend_message(SPACE, text="hi", run_context=context))
        assert "error" not in json.loads(await tools.alist_messages(space_id=SPACE))
        assert "error" not in json.loads(await tools.aset_space_typing(SPACE, False))
        assert "error" not in json.loads(await tools.amark_message_read("pho_msg_9"))

    entity = FakeEntity(during_run=reply_with_tools)

    assert await PhotonResponder(entity.agent, client).handle(inbound()) is Disposition.HANDLED

    [first, second, third] = sent(sends)
    assert {sender for _, sender, _ in (first, second, third)} == {LINE}
    assert first[2].startswith("evt_1.") and first[2].endswith(".1") and second[2].endswith(".2")
    assert third[2] == first[2] and second[2].rsplit(".", 1)[0] == first[2].rsplit(".", 1)[0]
    assert messages.calls.last.request.url.params["perspectiveUserId"] == LINE
    controls = [json.loads(call.request.content) for call in sends.calls]
    controls = [body for body in controls if body["content"]["type"] in {"typing", "message.read"}]
    assert [(body["content"]["type"], body["senderId"]) for body in controls] == [("typing", LINE)]
    assert [call.request.url.params["actorId"] for call in reads.calls] == [LINE]


async def test_a_redelivered_event_repeats_its_keys_unless_the_content_changed(
    make_client: ClientFactory,
    photon: MockRouter,
    sends: Route,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    photon.post(api_url("/attachments")).respond(201, json=attachment_json())
    client = make_client()
    tools = PhotonTools(client, attachment_dir=tmp_path)
    photo = tmp_path / "a.png"
    monkeypatch.chdir(tmp_path)

    async def deliver_once(attachment: str, **options: Any) -> str:
        """A fresh responder, as after a restart, answers the same event by sending the photo."""

        async def send_photo(run: dict[str, Any]) -> None:
            await tools.asend_message(SPACE, attachments=[attachment], **options)

        await PhotonResponder(FakeEntity(during_run=send_photo).agent, client).handle(inbound())
        return sent(sends)[-1][2]

    photo.write_bytes(b"one")
    relative = await deliver_once("./a.png")
    absolute = await deliver_once(str(photo), email=EmailOptions())
    photo.write_bytes(b"two")
    changed = await deliver_once(str(photo))

    assert relative == absolute != changed
    assert relative.startswith("evt_1.") and changed.startswith("evt_1.")


@pytest.mark.parametrize("elsewhere", ["other space", "other project"])
async def test_with_project_reach_tools_outside_the_inbound_space_and_project_send_as_usual(
    make_client: ClientFactory, photon: MockRouter, sends: Route, elsewhere: str
) -> None:
    client = make_client(agent_user_id=FIXED)
    if elsewhere == "other space":
        tools, space, route = PhotonTools(client), "pho_spc_other", sends
    else:
        other = make_client(project_id="pho_prj_other", agent_user_id=FIXED)
        route = photon.post(api_url("/messages", project="pho_prj_other")).respond(202, json=message_json())
        tools, space = PhotonTools(other), SPACE

    async def send_elsewhere(run: dict[str, Any]) -> None:
        await tools.asend_message(space, text="elsewhere")

    await PhotonResponder(FakeEntity(during_run=send_elsewhere).agent, client, reach="project").handle(inbound())

    [(_, sender, key)] = [send for send in sent(route) if send[0] == "elsewhere"]
    assert sender == FIXED and not key.startswith("evt_1.")
    assert ("hello back", LINE, "evt_1.reply") in sent(sends)


async def test_a_run_that_fails_after_a_tool_reply_still_sends_the_error_message(
    make_client: ClientFactory, sends: Route
) -> None:
    client = make_client()
    tools = PhotonTools(client)

    async def reply_then_fail(run: dict[str, Any]) -> None:
        await tools.asend_message(SPACE, text="tool reply")
        raise RuntimeError("failed after replying")

    responder = PhotonResponder(FakeEntity(during_run=reply_then_fail).agent, client, error_message="error reply")
    await responder.handle(inbound())

    assert [(text, key.startswith("evt_1.")) for text, _, key in sent(sends)] == [
        ("tool reply", True),
        ("error reply", True),
    ]
    assert sent(sends)[-1][2] == "evt_1.error"


async def test_a_remote_agent_answers_with_its_result_and_tools_here_do_not_count_as_its_reply(
    make_client: ClientFactory, sends: Route, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(agent_user_id=FIXED)
    tools = PhotonTools(client)
    remote = RemoteAgent(base_url="http://remote.agent.test", agent_id="remote")

    async def run_remotely(input: str, **options: Any) -> RunResult:
        await tools.asend_message(SPACE, text="from this process")
        return RunResult(content="remote answer")

    monkeypatch.setattr(remote, "arun", run_remotely)

    await PhotonResponder(remote, client).handle(inbound())

    [(_, local_sender, local_key), answer] = sent(sends)
    assert local_sender == FIXED and not local_key.startswith("evt_1.")
    assert answer == ("remote answer", LINE, "evt_1.reply")


@pytest.mark.parametrize("shape", ["agent", "team", "workflow"])
async def test_a_tool_reply_inside_a_real_agno_run_replaces_the_automatic_answer(
    make_client: ClientFactory, sends: Route, shape: str
) -> None:
    client = make_client()
    send = ("send_message", {"space_id": SPACE, "text": "replied with a tool"})
    writer = Agent(name="writer", id="writer", model=ScriptedModel([send]), tools=[PhotonTools(client)])
    entity: Agent | Team | Workflow
    if shape == "agent":
        entity = writer
    elif shape == "team":
        delegate = ("delegate_task_to_member", {"member_id": "writer", "task": "Reply to the person."})
        entity = Team(members=[writer], model=ScriptedModel([delegate]))
    else:
        entity = Workflow(name="reply", steps=[Step(name="write", agent=writer)])

    assert await PhotonResponder(entity, client).handle(inbound()) is Disposition.HANDLED

    [(text, sender, key)] = sent(sends)
    assert (text, sender) == ("replied with a tool", LINE)
    assert key.startswith("evt_1.") and key != "evt_1.reply"
