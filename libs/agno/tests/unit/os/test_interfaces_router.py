"""The /interfaces API and the Slack webhooks through a real AgentOS, from creating an interface to its answer in Slack.

Only Slack's Web API is faked, where the requests leave the process. Every response and log line is checked for the
secrets the setup handles.
"""

import asyncio
import itertools
import json
import subprocess
import sys
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Tuple
from unittest.mock import AsyncMock
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

pytest.importorskip("slack_bolt", reason="slack_bolt not installed")
pytest.importorskip("cryptography", reason="cryptography not installed")

import jwt
from fastapi.testclient import TestClient
from slack_sdk.web.async_base_client import AsyncBaseClient

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.config import AuthorizationConfig
from agno.os.public import PublicSurface
from agno.os.settings import AgnoAPISettings
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.team import Team
from agno.utils.encryption import generate_encryption_key

from .interfaces.conftest import (
    capture_agno_logs,
    make_action_body,
    make_event_body,
    make_signed_request,
    wait_until,
)

OS_ID = "interfaces-os"
OS_KEY = "interfaces-os-key"
JWT_SECRET = "interfaces-jwt-secret-of-32-characters"
ENCRYPTION_KEY = generate_encryption_key()

CONFIGURATION_TOKEN = "xoxe.xoxp-1-configuration-token"
CLIENT_SECRET = "client-secret-value"
SIGNING_SECRET = "signing-secret-value"
BOT_TOKEN = "xoxb-installed-bot-token"
# Everything encrypted with the key starts with these letters, and is not to be shown either
CIPHERTEXT = "gAAAA"
SECRETS = (CONFIGURATION_TOKEN, CLIENT_SECRET, SIGNING_SECRET, BOT_TOKEN, ENCRYPTION_KEY, CIPHERTEXT)

WORKSPACE = {"app_id": "A0APP", "workspace_id": "T0ACME", "workspace_name": "Acme <b>", "bot_user_id": "U0BOT"}
CREDENTIALS = {"bot_token": BOT_TOKEN, "signing_secret": SIGNING_SECRET}

SLACK_REPLIES: Dict[str, Dict[str, Any]] = {
    "apps.manifest.create": {
        "app_id": "A0APP",
        "credentials": {"client_id": "111.222", "client_secret": CLIENT_SECRET, "signing_secret": SIGNING_SECRET},
    },
    "oauth.v2.access": {
        "access_token": BOT_TOKEN,
        "bot_user_id": "U0BOT",
        "team": {"id": "T0ACME", "name": "Acme <b>"},
    },
    "auth.test": {"team_id": "T0ACME", "team": "Acme <b>", "user_id": "U0BOT", "bot_id": "B0BOT"},
    "bots.info": {"bot": {"id": "B0BOT", "app_id": "A0APP"}},
    "chat.postMessage": {"ts": "1700000001.000100"},
}


def secrets_in(printed: str) -> List[str]:
    return [secret for secret in SECRETS if secret in printed]


class SlackApi:
    """The calls made to Slack: the method, the token it was called with and its parameters."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, Optional[str], Dict[str, Any]]] = []

    def answer(self, method: str, token: Optional[str], params: Dict[str, Any]) -> Dict[str, Any]:
        self.calls.append((method, token, params))
        return {"ok": True, **SLACK_REPLIES.get(method, {})}

    def replies(self) -> List[Tuple[Optional[str], str]]:
        """What the bot said, with the token it said it with."""
        return [(token, params["text"]) for method, token, params in self.calls if method == "chat.postMessage"]


@pytest.fixture(autouse=True)
def slack(monkeypatch) -> SlackApi:
    api = SlackApi()

    async def setup_call(_: Any, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "slack.com", f"network call to {request.url.host}"
        body = (await request.aread()).decode()
        is_json = "json" in request.headers.get("content-type", "")
        params = json.loads(body) if is_json else dict(parse_qsl(body or request.url.query.decode()))
        token = request.headers.get("authorization", "").replace("Bearer ", "")
        return httpx.Response(200, json=api.answer(request.url.path.rpartition("/")[2], token, params))

    async def bot_call(client: Any, api_method: str, **request: Any) -> Dict[str, Any]:
        return api.answer(api_method, client.token, {**(request.get("params") or {}), **(request.get("json") or {})})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", setup_call)
    monkeypatch.setattr(AsyncBaseClient, "api_call", bot_call)
    return api


@pytest.fixture(autouse=True)
def _environment(monkeypatch):
    monkeypatch.setenv("AGNO_ENCRYPTION_KEY", ENCRYPTION_KEY)
    monkeypatch.setenv("AGENTOS_URL", "https://os.example.com")
    for name in ("OS_SECURITY_KEY", "SLACK_TOKEN", "SLACK_SIGNING_SECRET"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_secret_is_logged(caplog, monkeypatch):
    """Every test also checks its own log lines."""
    logged = capture_agno_logs(caplog, monkeypatch)
    yield
    assert secrets_in(logged()) == []


@pytest.fixture
def db(tmp_path) -> SqliteDb:
    return SqliteDb(db_file=str(tmp_path / "os.db"))


def answering(agent_id: str) -> Agent:
    """An agent that answers without a model, after a moment, and remembers what it was asked."""

    async def answer(*_: Any, **__: Any) -> RunOutput:
        await asyncio.sleep(0.1)
        return RunOutput(content=f"{agent_id} answers", status=RunStatus.completed)

    agent = Agent(id=agent_id, name=agent_id.title())
    agent.arun = AsyncMock(side_effect=answer)  # type: ignore[method-assign]
    return agent


def asked(agent: Agent) -> List[str]:
    return [call.args[0] for call in agent.arun.call_args_list]  # type: ignore[attr-defined]


@pytest.fixture
def support() -> Agent:
    return answering("support")


@pytest.fixture
def finance() -> Agent:
    return answering("finance")


@contextmanager
def serving(db: Any, *agents: Agent, **os_settings: Any) -> Iterator[TestClient]:
    """A started AgentOS. No response it gives may hold a secret, except a 422, which repeats what the caller sent."""
    app = AgentOS(id=OS_ID, db=db, agents=list(agents), telemetry=False, **os_settings).get_app()
    answered: List[str] = []

    def remember(response: httpx.Response) -> None:
        if response.status_code != 422:
            answered.append(f"{response.headers} {response.read()!r}")

    with TestClient(app) as client:
        client.event_hooks = {"response": [remember]}
        yield client
    assert secrets_in(" ".join(answered)) == []


KEY = {"Authorization": f"Bearer {OS_KEY}"}
WITH_KEY: Dict[str, Any] = {"settings": AgnoAPISettings(os_security_key=OS_KEY)}


def with_authorization(**config: Any) -> Dict[str, Any]:
    config = {"verification_keys": [JWT_SECRET], "algorithm": "HS256", **config}
    return {"authorization": True, "authorization_config": AuthorizationConfig(**config)}


def login(user_id: str, *scopes: str) -> Dict[str, str]:
    claims = {"sub": user_id, "aud": OS_ID, "scopes": list(scopes), "exp": int(time.time()) + 600}
    return {"Authorization": f"Bearer {jwt.encode(claims, JWT_SECRET, algorithm='HS256')}"}


def create(client: TestClient, headers: Dict[str, str], **fields: Any) -> str:
    """Create an interface on the support agent and return its ID."""
    body = {"name": "Support", "platform": "slack", "preferences": {"streaming": False}, **fields}
    if not {"team_id", "workflow_id"} & set(body):
        body.setdefault("agent_id", "support")
    response = client.post("/interfaces", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def connect(client: TestClient, headers: Dict[str, str], **fields: Any) -> str:
    """Create an interface connected by hand and return its ID."""
    interface_id = create(client, headers, **fields)
    response = client.put(f"/interfaces/{interface_id}/credentials", json=CREDENTIALS, headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "connected", response.text
    return interface_id


_message_numbers = itertools.count(1)


def send(client: TestClient, interface_id: str, text: str = "hello", secret: str = SIGNING_SECRET) -> httpx.Response:
    """Send a direct message to the bot as Slack does, without an AgentOS login."""
    number = next(_message_numbers)
    body = make_event_body(text=text, ts=f"1700000000.{number:06}", event_id=f"Ev{number}")
    return make_signed_request(client, body, secret, f"/hooks/slack/{interface_id}/events")


# ----------------------------------------------------------------- setting up


@pytest.fixture(params=["security key", "authorization"])
def os_with_login(request, db, support) -> Iterator[Tuple[TestClient, Dict[str, str]]]:
    """An AgentOS that needs a login, and the login of its admin."""
    if request.param == "security key":
        with serving(db, support, **WITH_KEY) as client:
            yield client, KEY
    else:
        with serving(db, support, **with_authorization()) as client:
            yield client, login("admin", "agent_os:admin")


def test_a_setup_with_a_configuration_token(os_with_login, slack, support):
    client, admin = os_with_login
    interface_id = create(client, admin, preferences={"streaming": False, "reply_to_thread_after_mention": True})

    def status() -> Tuple[str, Optional[Dict[str, str]]]:
        [listed] = client.get("/interfaces", headers=admin).json()["data"]
        assert listed == client.get(f"/interfaces/{interface_id}", headers=admin).json()
        return listed["status"], listed.get("workspace")

    assert status() == ("disconnected", None)
    setup = client.post(
        f"/interfaces/{interface_id}/slack/setup", json={"configuration_token": CONFIGURATION_TOKEN}, headers=admin
    )
    assert setup.status_code == 200, setup.text
    assert status() == ("pending_oauth", {"app_id": "A0APP"})

    # Slack sends the admin's browser and its events to the URLs it was given, without an AgentOS login
    [(method, token, params)] = slack.calls
    assert (method, token) == ("apps.manifest.create", CONFIGURATION_TOKEN)
    events = json.loads(params["manifest"])["settings"]["event_subscriptions"]
    assert "message.channels" in events["bot_events"]
    events_url = urlsplit(events["request_url"])
    link = dict(parse_qsl(urlsplit(setup.json()["authorize_url"]).query))
    assert events_url.netloc == urlsplit(link["redirect_uri"]).netloc == "os.example.com"
    callback = {"code": "code-1", "state": link["state"]}
    page = client.get(urlsplit(link["redirect_uri"]).path, params=callback)
    assert page.status_code == 200 and "Acme &lt;b&gt; is connected" in page.text
    assert status() == ("connected", WORKSPACE)

    # The routes that show every component show this one too. What they answer is checked for secrets like the rest
    for path in ("/components", f"/components/{interface_id}", f"/components/{interface_id}/configs"):
        assert interface_id in client.get(path, headers=admin).text
    assert client.get("/config", headers=admin).status_code == 200

    event = make_signed_request(client, make_event_body(text="hello"), SIGNING_SECRET, events_url.path)
    assert event.status_code == 200
    wait_until(slack.replies)
    assert asked(support) == ["hello"]
    assert slack.replies() == [(BOT_TOKEN, "support answers")]

    # The link works once
    replayed = client.get(urlsplit(link["redirect_uri"]).path, params=callback)
    assert replayed.status_code == 400 and "Slack is not connected" in replayed.text
    # Without a token there is a new link for the same app, and it stays connected meanwhile
    slack.calls.clear()
    again = client.post(f"/interfaces/{interface_id}/slack/setup", headers=admin)
    assert again.status_code == 200 and again.json()["app_id"] == "A0APP"
    assert again.json()["authorize_url"] != setup.json()["authorize_url"]
    assert slack.calls == []
    assert status() == ("connected", WORKSPACE)


def test_a_setup_by_hand(db, slack, support):
    with serving(db, support, **WITH_KEY) as client:
        interface_id = create(client, KEY, preferences={"streaming": False, "reply_to_mentions_only": False})
        by_hand = client.get(f"/interfaces/{interface_id}/slack/manifest", headers=KEY).json()
        create_link = urlsplit(by_hand["create_app_url"])
        assert create_link.netloc == "api.slack.com"
        assert json.loads(dict(parse_qsl(create_link.query))["manifest_json"]) == by_hand["manifest"]
        assert by_hand["manifest"]["display_information"]["name"] == "Support"
        connected = client.put(f"/interfaces/{interface_id}/credentials", json=CREDENTIALS, headers=KEY)
        assert connected.status_code == 200, connected.text
        assert (connected.json()["status"], connected.json()["workspace"]) == ("connected", WORKSPACE)
        events = by_hand["manifest"]["settings"]["event_subscriptions"]
        assert "message.channels" in events["bot_events"]
        path = urlsplit(events["request_url"]).path
        assert make_signed_request(client, make_event_body(text="hello"), SIGNING_SECRET, path).status_code == 200
    # AgentOS has stopped, after the run it had in flight
    assert slack.replies() == [(BOT_TOKEN, "support answers")]


# ----------------------------------------------------------------- who may do what

READS = [
    ("GET", "/interfaces", None),
    ("GET", "/interfaces/{id}", None),
    ("GET", "/interfaces/{id}/slack/manifest", None),
]
WRITES = [
    ("POST", "/interfaces", {"name": "Second", "platform": "slack", "agent_id": "support"}),
    ("PATCH", "/interfaces/{id}", {"name": "Renamed"}),
]
CONNECTS = [
    ("POST", "/interfaces/{id}/slack/setup", {"configuration_token": CONFIGURATION_TOKEN}),
    ("PUT", "/interfaces/{id}/credentials", CREDENTIALS),
]
DELETES = [
    ("DELETE", "/interfaces/{id}/credentials", None),
    ("DELETE", "/interfaces/{id}", None),
]
CHANGES = WRITES + CONNECTS + DELETES
SCOPED = [(route, "interfaces:read") for route in READS]
SCOPED += [(route, "interfaces:write") for route in WRITES]
# Whoever connects a bot can sign messages with its secret, in the name of any user
SCOPED += [(route, "agent_os:admin") for route in CONNECTS]
SCOPED += [(route, "interfaces:delete") for route in DELETES]


def call(
    client: TestClient, route: Tuple[str, str, Any], interface_id: str, headers: Optional[Dict[str, str]] = None
) -> int:
    method, path, body = route
    return client.request(method, path.format(id=interface_id), json=body, headers=headers).status_code


def test_without_a_login_interfaces_are_read_only(db, slack, support):
    with serving(db, support, **WITH_KEY) as client:
        interface_id = create(client, KEY)
        kept = client.get("/interfaces", headers=KEY).json()
        # A key that is set is needed to read as well
        assert [call(client, route, interface_id) for route, _ in SCOPED] == [401] * len(SCOPED)
    # The same database behind an AgentOS that asks nobody to log in. Anyone may schedule a call there as well, which
    # the scheduler then makes with the internal token
    with serving(db, support, internal_service_token="internal-token") as client:
        for headers in ({}, {"Authorization": "Bearer internal-token"}):
            assert [call(client, route, interface_id, headers) for route in READS] == [200] * len(READS)
            assert [call(client, route, interface_id, headers) for route in CHANGES] == [401] * len(CHANGES)
        refusal = client.post("/interfaces", json=WRITES[0][2])
        assert "OS_SECURITY_KEY" in refusal.json()["detail"]
        assert client.get("/interfaces").json() == kept
    assert slack.calls == []


def test_the_security_key_opens_every_route(db, support):
    with serving(db, support, **WITH_KEY) as client:
        interface_id = create(client, KEY)
        answers = [call(client, route, interface_id, KEY) for route in READS + CHANGES]
    assert answers == [200, 200, 200, 201, 200, 200, 200, 204, 204]


def test_slacks_own_requests_are_checked_by_their_signature_and_state(os_with_login, support):
    client, admin = os_with_login
    interface_id = connect(client, admin)
    click = make_signed_request(
        client, make_action_body("unknown"), SIGNING_SECRET, f"/hooks/slack/{interface_id}/interactions"
    )
    assert click.status_code == 200
    # Refused by the interface and not by the login: a 401 would mean Slack can never get through
    assert send(client, interface_id, secret="another-secret").status_code == 403
    assert client.post(f"/hooks/slack/{interface_id}/events", json={}).status_code == 403
    assert client.get("/hooks/slack/oauth/callback", params={"code": "c", "state": "forged"}).status_code == 400
    cancelled = client.get("/hooks/slack/oauth/callback", params={"error": "access_denied"})
    assert cancelled.status_code == 400 and "cancelled" in cancelled.text
    assert client.get("/interfaces").status_code == 401
    assert asked(support) == []


def test_slack_gets_through_a_public_surface_and_strangers_do_not(support):
    # A public AgentOS needs Postgres, which nothing here connects to
    db = PostgresDb(db_url="postgresql+psycopg://unused:unused@127.0.0.1:1/unused")
    public = PublicSurface(agents=[support])
    agent_os = AgentOS(id=OS_ID, db=db, agents=[support], public=public, auto_provision_dbs=False, telemetry=False)
    client = TestClient(agent_os.get_app())
    for path in ("events", "interactions"):
        refusal = client.post(f"/hooks/slack/slack-1/{path}")
        assert (refusal.status_code, refusal.json()) == (403, {"detail": "Invalid signature"})
    cancelled = client.get("/hooks/slack/oauth/callback", params={"error": "access_denied"})
    assert cancelled.status_code == 400 and "cancelled" in cancelled.text
    for method, path, body in READS + CHANGES:
        assert client.request(method, path.format(id="slack-1"), json=body).status_code in (401, 404), path


def test_every_route_needs_its_scope(db, slack, support):
    interface_scopes = {"interfaces:read", "interfaces:write", "interfaces:delete"}
    with serving(db, support, **with_authorization()) as client:
        interface_id = create(client, login("admin", "agent_os:admin"))
        for route, scope in SCOPED:
            others = login("user", "agents:run", *(interface_scopes - {scope}))
            assert call(client, route, interface_id, others) == 403, route
        assert slack.calls == []
        for route, scope in SCOPED:
            assert call(client, route, interface_id, login("user", "agents:run", scope)) in (200, 201, 204), route


def test_a_target_is_chosen_only_by_who_may_run_it(db, support, finance):
    team = Team(id="board", name="Board", members=[finance])
    scopes = ("interfaces:read", "interfaces:write", "interfaces:delete", "agents:support:run")
    with serving(db, support, finance, teams=[team], **with_authorization()) as client:
        user, admin = login("user", *scopes), login("admin", "agent_os:admin")
        own = create(client, user)
        for target in ({"agent_id": "finance"}, {"team_id": "board"}):
            body = {"name": "Finance", "platform": "slack", **target}
            assert client.post("/interfaces", json=body, headers=user).status_code == 403
            assert client.patch(f"/interfaces/{own}", json=target, headers=user).status_code == 403
        assert client.get(f"/interfaces/{own}", headers=user).json()["agent_id"] == "support"

        # Taking access away needs no more than interfaces:write, giving it back does
        others = create(client, admin, agent_id="finance")
        disabled = client.patch(f"/interfaces/{others}", json={"enabled": False}, headers=user)
        assert disabled.status_code == 200 and disabled.json()["status"] == "disabled"
        assert client.patch(f"/interfaces/{others}", json={"enabled": True}, headers=user).status_code == 403
        assert client.get(f"/interfaces/{others}", headers=user).json()["enabled"] is False


def test_with_user_isolation_others_can_read_an_interface_but_not_change_it(db, slack, support):
    scopes = ("interfaces:read", "interfaces:write", "interfaces:delete", "agents:run")
    with serving(db, support, **with_authorization(user_isolation=True)) as client:
        owner, other = login("owner", *scopes), login("other", *scopes)
        interface_id = create(client, owner)
        assert call(client, CONNECTS[1], interface_id, login("admin", "agent_os:admin")) == 200
        slack.calls.clear()
        shown = client.get(f"/interfaces/{interface_id}", headers=owner).json()
        assert client.get(f"/interfaces/{interface_id}", headers=other).json() == shown
        assert client.get("/interfaces", headers=other).json()["data"] == [shown]
        changes = [route for route in CHANGES if "{id}" in route[1]]
        assert [call(client, route, interface_id, other) for route in changes] == [403] * len(changes)
        assert slack.calls == []
        assert client.get(f"/interfaces/{interface_id}", headers=owner).json() == shown
        assert client.patch(f"/interfaces/{interface_id}", json={"name": "Mine"}, headers=owner).status_code == 200


# ----------------------------------------------------------------- changing an interface


def test_an_edit_changes_only_what_it_names(db, support, finance):
    team = Team(id="board", name="Board", members=[finance])
    with serving(db, support, finance, teams=[team], **WITH_KEY) as client:
        preferences = {"streaming": False, "loading_text": "On it", "loading_messages": ["One moment"]}
        interface_id = connect(client, KEY, preferences=preferences)
        url = f"/interfaces/{interface_id}"
        before = client.get(url, headers=KEY).json()

        def edit(**changes: Any) -> Dict[str, Any]:
            response = client.patch(url, json=changes, headers=KEY)
            assert response.status_code == 200, response.text
            assert response.json() == client.get(url, headers=KEY).json()
            return {name: value for name, value in response.json().items() if name != "updated_at"}

        expected = {name: value for name, value in before.items() if name != "updated_at"}
        expected["name"] = "Renamed"
        assert edit(name="Renamed") == expected
        expected["preferences"] = {**expected["preferences"], "markdown": False}
        assert edit(preferences={"markdown": False}) == expected
        assert expected["preferences"]["loading_text"] == "On it"
        # A null resets a preference
        assert expected["preferences"].pop("loading_messages") == ["One moment"]
        assert edit(preferences={"loading_messages": None}) == expected
        del expected["agent_id"]
        assert edit(team_id="board") == {**expected, "team_id": "board"}
        assert edit(agent_id="finance") == {**expected, "agent_id": "finance"}

        assert send(client, interface_id, "hello").status_code == 200
        wait_until(lambda: asked(finance))
    assert (asked(finance), asked(support)) == (["hello"], [])


def test_an_edit_does_not_overwrite_one_made_at_the_same_time(db, support, monkeypatch):
    upsert_config = db.upsert_config

    def after_another_edit(interface_id: str, **edit: Any) -> Any:
        upsert_config(interface_id, config={**edit["config"], "enabled": False}, stage="published")
        return upsert_config(interface_id, **edit)

    with serving(db, support, **WITH_KEY) as client:
        url = f"/interfaces/{create(client, KEY)}"
        monkeypatch.setattr(db, "upsert_config", after_another_edit)
        assert client.patch(url, json={"preferences": {"markdown": False}}, headers=KEY).status_code == 409
        assert client.get(url, headers=KEY).json()["status"] == "disabled"


def test_a_disabled_interface_acks_and_answers_nobody(db, support):
    with serving(db, support, **WITH_KEY) as client:
        interface_id = connect(client, KEY)
        for enabled, status, message in ((False, "disabled", "is anyone there"), (True, "connected", "hello")):
            edited = client.patch(f"/interfaces/{interface_id}", json={"enabled": enabled}, headers=KEY)
            assert edited.json()["status"] == status
            assert send(client, interface_id, message).status_code == 200
        wait_until(lambda: asked(support))
    assert asked(support) == ["hello"]


def test_deleting_an_interface_deletes_its_credentials(db, support):
    with serving(db, support, **WITH_KEY) as client:
        interface_id = connect(client, KEY)
        assert send(client, interface_id, "hello").status_code == 200
        wait_until(lambda: asked(support))
        assert db.get_auth_token("interface", None, interface_id) is not None
        assert client.delete(f"/interfaces/{interface_id}", headers=KEY).status_code == 204
        assert db.get_auth_token("interface", None, interface_id) is None
        assert db.get_component(interface_id, include_deleted=True) is None
        assert client.get(f"/interfaces/{interface_id}", headers=KEY).status_code == 404
        assert send(client, interface_id, "still there").status_code == 403
    assert asked(support) == ["hello"]


# ----------------------------------------------------------------- failures


@pytest.mark.parametrize("blank", ["bot_token", "signing_secret"])
def test_a_blank_credential_is_refused_and_the_others_have_their_spaces_removed(db, support, slack, blank):
    with serving(db, support, **WITH_KEY) as client:
        interface_id = connect(client, KEY)
        url = f"/interfaces/{interface_id}/credentials"
        assert client.put(url, json={**CREDENTIALS, blank: "  "}, headers=KEY).status_code == 422
        assert send(client, interface_id).status_code == 200
        pasted = {name: f" {value}\n" for name, value in CREDENTIALS.items()}
        slack.calls.clear()
        assert client.put(url, json=pasted, headers=KEY).status_code == 200
        assert {token for _, token, _ in slack.calls} == {BOT_TOKEN}
        assert send(client, interface_id).status_code == 200


@pytest.mark.parametrize("route, slack_method", [(CONNECTS[0], "apps.manifest.create"), (CONNECTS[1], "auth.test")])
def test_nothing_is_kept_of_an_interface_deleted_while_slack_answers(
    db, support, slack, monkeypatch, route, slack_method
):
    answer = slack.answer

    def delete_meanwhile(method: str, *request: Any) -> Dict[str, Any]:
        if method == slack_method:
            assert db.delete_component(interface_id, hard_delete=True)
        return answer(method, *request)

    with serving(db, support, **WITH_KEY) as client:
        interface_id = create(client, KEY)
        monkeypatch.setattr(slack, "answer", delete_meanwhile)
        assert call(client, route, interface_id, KEY) == 404
    # No route could delete them any more
    assert db.get_auth_token("interface", None, interface_id) is None
    assert db.get_auth_token("interface_oauth_state", None, interface_id) is None


def test_a_rejected_body_is_not_logged(db, support, caplog):
    rejected = [
        ("POST", "/interfaces", {"name": "Support", "platform": "slack", "agent_id": "support", **CREDENTIALS}),
        ("PATCH", "/interfaces/{id}", {"preferences": {"loading_text": [BOT_TOKEN]}}),
        ("POST", "/interfaces/{id}/slack/setup", {"configuration_token": [CONFIGURATION_TOKEN]}),
        ("PUT", "/interfaces/{id}/credentials", {"bot_token": BOT_TOKEN}),
    ]
    with serving(db, support, **WITH_KEY) as client:
        interface_id = create(client, KEY)
        assert [call(client, route, interface_id, KEY) for route in rejected] == [422] * len(rejected)
    # The log still says which field was wrong
    logged = [record.getMessage() for record in caplog.records if "Validation error" in record.getMessage()]
    assert len(logged) == len(rejected) and "signing_secret" in logged[-1]


WITHOUT_THE_SLACK_EXTRA = """
import json, sys
sys.modules["slack_bolt"] = sys.modules["slack_sdk"] = None
from fastapi.testclient import TestClient
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.settings import AgnoAPISettings

settings = AgnoAPISettings(os_security_key="key")
agent_os = AgentOS(db=SqliteDb(db_file=sys.argv[1]), agents=[Agent(id="support")], settings=settings, telemetry=False)
with TestClient(agent_os.get_app(), headers={"Authorization": "Bearer key"}) as client:
    created = client.post("/interfaces", json={"name": "Support", "platform": "slack", "agent_id": "support"})
    setup = client.post(f"/interfaces/{created.json()['id']}/slack/setup", json={"configuration_token": "t"})
    listed = client.get("/interfaces")
print(json.dumps([[listed.status_code, listed.json()], [setup.status_code, setup.json()]]))
"""


def test_an_agentos_without_the_slack_extra_says_what_to_install(tmp_path):
    # In a process of its own, because this one has the Slack modules imported already
    script = [sys.executable, "-c", WITHOUT_THE_SLACK_EXTRA, str(tmp_path / "os.db")]
    finished = subprocess.run(script, capture_output=True, text=True)
    assert finished.returncode == 0, finished.stderr
    (list_status, listed), (setup_status, setup) = json.loads(finished.stdout.splitlines()[-1])
    assert list_status == 200 and listed["data"][0]["status"] == "disconnected"
    assert setup_status == 503 and "agno[slack]" in setup["detail"]


def test_a_database_without_the_component_catalog_has_no_interfaces(support):
    with serving(InMemoryDb(), support, **with_authorization()) as client:
        admin = login("admin", "agent_os:admin")
        for route in READS + CHANGES:
            assert call(client, route, "support-slack", admin) == 503, route
        assert "SqliteDb" in client.get("/interfaces", headers=admin).json()["detail"]
        # Nothing answers at the webhooks, so they are not open to the public either
        assert send(client, "support-slack").status_code == 401
        assert client.get("/hooks/slack/oauth/callback").status_code == 401
