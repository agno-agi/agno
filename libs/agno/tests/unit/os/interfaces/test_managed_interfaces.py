"""Managed interfaces: stored config, encrypted credentials, and the runtime that answers Slack's webhooks.

SLACK_TOKEN and SLACK_SIGNING_SECRET name another bot in every test, so a fallback to the environment shows up as a
request served for the wrong bot.
"""

import asyncio
import fnmatch
import itertools
import json
import sys
import time
from types import SimpleNamespace
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

import httpx
import pytest

pytest.importorskip("slack_bolt", reason="slack_bolt not installed")
pytest.importorskip("cryptography", reason="cryptography not installed")

from fastapi import FastAPI, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy import inspect, text

from agno.agent import Agent
from agno.agent.factory import AgentFactory
from agno.db.base import ComponentType
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.managed import (
    MANAGED_INTERFACE_PUBLIC_PATHS,
    MAX_SLACK_WEBHOOK_BODY_BYTES,
    SLACK_TIMESTAMP_MAX_SKEW_SECONDS,
    CredentialStoreError,
    EncryptionNotConfiguredError,
    InterfaceConfig,
    InterfaceCredentialStore,
    InterfaceRuntime,
    SlackInterfacePreferences,
    describe_config_error,
    is_managed_interface_public_route,
    stores_managed_interfaces,
)
from agno.os.interfaces.slack import Slack
from agno.os.interfaces.slack.ids import ACTION_DISMISS
from agno.registry._reserved import RESERVED_MANAGER_IDS
from agno.team import Team
from agno.utils.encryption import encrypt_dict, generate_encryption_key, is_encrypted
from agno.workflow import Step, Workflow

from .conftest import BOT_USER_ID, capture_agno_logs, make_action_body, make_event_body, sign

pytestmark = pytest.mark.usefixtures("auth_test_mock")

_ROUTER = "agno.os.interfaces.slack.router"

INTERFACE_ID = "support-slack"
WORKSPACE_ID = "T123"
BOT_TOKEN = "xoxb-stored-bot-token"
SIGNING_SECRET = "stored-signing-secret"
CLIENT_SECRET = "stored-client-secret"
ENV_BOT_TOKEN = "xoxb-environment-bot-token"
ENV_SIGNING_SECRET = "environment-signing-secret"
SECRETS = (BOT_TOKEN, SIGNING_SECRET, CLIENT_SECRET, ENV_BOT_TOKEN, ENV_SIGNING_SECRET)


@pytest.fixture
def key() -> str:
    return generate_encryption_key()


@pytest.fixture(autouse=True)
def _environment(monkeypatch, key):
    monkeypatch.setenv("AGNO_ENCRYPTION_KEY", key)
    monkeypatch.setenv("SLACK_TOKEN", ENV_BOT_TOKEN)
    monkeypatch.setenv("SLACK_SIGNING_SECRET", ENV_SIGNING_SECRET)


@pytest.fixture(autouse=True)
def _no_secret_is_logged(caplog, monkeypatch):
    """Every test also checks its own log lines."""
    logged = capture_agno_logs(caplog, monkeypatch)
    yield
    text = logged()
    assert [secret for secret in SECRETS if secret in text] == []


@pytest.fixture
def db(tmp_path) -> SqliteDb:
    return SqliteDb(db_file=str(tmp_path / "os.db"))


@pytest.fixture
def store(db) -> InterfaceCredentialStore:
    return InterfaceCredentialStore(db)


def connected(**overrides: Any) -> Dict[str, Any]:
    return {
        "app_id": "A123",
        "client_id": "111.222",
        "client_secret": CLIENT_SECRET,
        "signing_secret": SIGNING_SECRET,
        "bot_token": BOT_TOKEN,
        "workspace_id": WORKSPACE_ID,
        "workspace_name": "Acme",
        "bot_user_id": BOT_USER_ID,
        **overrides,
    }


def token_rows(db: SqliteDb) -> List[Dict[str, Any]]:
    """The token table as stored, read past the db methods."""
    if not inspect(db.db_engine).has_table(db.auth_tokens_table_name):
        return []
    with db.db_engine.connect() as connection:
        rows = connection.execute(
            text(f"SELECT provider, user_id, service, token_data FROM {db.auth_tokens_table_name}")
        )
        return [{**row._mapping, "token_data": json.loads(row.token_data)} for row in rows]


def put_token_row(db: SqliteDb, token_data: Dict[str, Any], provider: str = "interface") -> None:
    """Write a row directly, as a restore, a copy or a hand edit would."""
    row = {"provider": provider, "user_id": None, "service": INTERFACE_ID, "token_data": token_data}
    assert db.upsert_auth_token({**row, "granted_scopes": []}) is not None


# ----------------------------------------------------------------- routes


def needs_no_login(path: str) -> bool:
    """Whether AuthMiddleware lets a path through, which it matches as jwt.py does."""
    return any(fnmatch.fnmatch(path, pattern) for pattern in MANAGED_INTERFACE_PUBLIC_PATHS)


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/hooks/slack/support-slack/events"),
        ("post", "/hooks/slack/support-slack/interactions"),
        ("POST", "/hooks/slack/Team_1.v2/events"),
        ("GET", "/hooks/slack/oauth/callback"),
    ],
)
def test_the_routes_slack_calls_are_public(method, path):
    assert is_managed_interface_public_route(method, path) is True
    assert needs_no_login(path)


@pytest.mark.parametrize(
    "path",
    [
        "/interfaces",
        "/interfaces/support-slack",
        "/interfaces/support-slack/credentials",
        "/interfaces/support-slack/slack/setup",
        "/interfaces/events",
        "/hooks/slack",
        "/hooks/slack/support-slack",
        "/hooks/slack/support-slack/setup",
        "/hooks/slack/oauth/start",
        "/hooks/telegram/support/events",
    ],
)
def test_the_api_keeps_its_login(path):
    assert not needs_no_login(path)


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/interfaces"),
        ("POST", "/interfaces"),
        ("GET", "/interfaces/support-slack"),
        ("POST", "/interfaces/support-slack/slack/setup"),
        ("PUT", "/interfaces/support-slack/credentials"),
        ("GET", "/hooks/slack/support-slack/events"),
        ("DELETE", "/hooks/slack/support-slack/events"),
        ("POST", "/hooks/slack/support-slack"),
        ("POST", "/hooks/slack/support-slack/setup"),
        ("POST", "/hooks/slack/support-slack/events/"),
        ("POST", "/hooks/slack/support-slack/events/more"),
        ("POST", "/hooks/slack/support-slack/events\n"),
        ("POST", "/hooks/slack//events"),
        ("POST", "/hooks/slack/../events"),
        ("POST", "/hooks/slack/a/b/events"),
        ("POST", "/hooks/telegram/support/events"),
        ("GET", "/hooks/slack/support-slack/callback"),
        ("POST", "/hooks/slack/oauth/callback"),
        ("DELETE", "/hooks/slack/oauth/callback"),
        ("GET", "/hooks/slack/oauth/start"),
        ("GET", "/hooks/slack/oauth/callback/more"),
        ("GET", "/hooks/slack/oauth/callback\n"),
        ("GET", "/oauth/slack/callback"),
    ],
)
def test_every_other_route_keeps_its_authentication(method, path):
    assert is_managed_interface_public_route(method, path) is False


@pytest.mark.parametrize("half", ["get_component", "upsert_auth_token"])
def test_a_database_needs_both_the_catalog_and_the_token_table(db, half):
    class HalfDb(InMemoryDb):
        pass

    setattr(HalfDb, half, lambda *args, **kwargs: None)
    assert stores_managed_interfaces(db) is True
    assert stores_managed_interfaces(InMemoryDb()) is False
    assert stores_managed_interfaces(HalfDb()) is False


# ----------------------------------------------------------------- config


@pytest.mark.parametrize(
    "targets",
    [
        {},
        {"agent_id": " "},
        {"agent_id": "support", "team_id": "desk"},
        {"agent_id": "support", "team_id": "desk", "workflow_id": "triage"},
    ],
)
def test_a_config_names_exactly_one_target(targets):
    with pytest.raises(ValidationError):
        InterfaceConfig(platform="slack", **targets)


@pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
def test_a_config_knows_its_target(kind):
    config = InterfaceConfig(platform="slack", **{f"{kind}_id": "support"})
    assert (config.target_type, config.target_id) == (kind, "support")


@pytest.mark.parametrize("reserved", sorted(RESERVED_MANAGER_IDS))
def test_a_config_cannot_target_a_built_in_manager(reserved):
    for field in ("agent_id", "team_id"):
        with pytest.raises(ValidationError):
            InterfaceConfig(platform="slack", **{field: reserved})


def test_slack_is_the_only_platform():
    with pytest.raises(ValidationError):
        InterfaceConfig(platform="telegram", agent_id="support")


@pytest.mark.parametrize(
    "name, value",
    [
        ("users", {"U1": "admin@example.com"}),
        ("default_role", "admin"),
        ("approvers", ["U1"]),
        ("resolve_user_identity", True),
        ("authorize_senders", False),
        ("token", "xoxb-1"),
        ("signing_secret", "s"),
    ],
)
def test_a_config_holds_neither_identity_nor_credentials(name, value):
    with pytest.raises(ValidationError):
        InterfaceConfig(platform="slack", agent_id="support", preferences={name: value})
    with pytest.raises(ValidationError):
        InterfaceConfig(platform="slack", agent_id="support", **{name: value})


@pytest.mark.parametrize(
    "fields", [{"bot_token": BOT_TOKEN}, {"enabled": BOT_TOKEN}, {"preferences": {"streaming": BOT_TOKEN}}]
)
def test_a_token_pasted_into_a_config_is_not_repeated_in_its_error(fields):
    with pytest.raises(ValidationError) as refusal:
        InterfaceConfig(platform="slack", agent_id="support", **fields)
    explained = describe_config_error(refusal.value)
    assert next(iter(fields)) in explained
    assert BOT_TOKEN not in f"{refusal.value} {explained}"


def test_preferences_keep_the_display_settings_given():
    config = InterfaceConfig(
        platform="slack", agent_id="support", preferences={"loading_text": "On it", "streaming": False}
    )
    assert (config.preferences.loading_text, config.preferences.streaming) == ("On it", False)


# ----------------------------------------------------------------- credential store


class TestCredentialStore:
    def test_credentials_are_ciphertext_at_rest(self, db, store, tmp_path):
        store.save_credentials(INTERFACE_ID, connected())
        [row] = token_rows(db)
        assert (row["provider"], row["user_id"], row["service"]) == ("interface", "", INTERFACE_ID)
        assert is_encrypted(row["token_data"])
        on_disk = b"".join(path.read_bytes() for path in tmp_path.iterdir() if path.is_file())
        assert INTERFACE_ID.encode() in on_disk
        assert [secret for secret in SECRETS if secret.encode() in on_disk] == []
        loaded = store.load_credentials(INTERFACE_ID)
        assert {name: loaded[name] for name in connected()} == connected()

    @pytest.mark.parametrize("bad_key", [None, "", "not-a-fernet-key"])
    def test_nothing_is_saved_without_a_usable_key(self, db, store, monkeypatch, bad_key):
        monkeypatch.delenv("AGNO_ENCRYPTION_KEY")
        if bad_key is not None:
            monkeypatch.setenv("AGNO_ENCRYPTION_KEY", bad_key)
        for save in (
            lambda: store.save_credentials(INTERFACE_ID, connected()),
            lambda: store.save_oauth_state(INTERFACE_ID, {"state": "s"}),
            store.require_encryption_ready,
        ):
            with pytest.raises(EncryptionNotConfiguredError, match="AGNO_ENCRYPTION_KEY") as refusal:
                save()
            assert "not-a-fernet-key" not in str(refusal.value)
        assert token_rows(db) == []

    def test_nothing_is_saved_without_the_cryptography_package(self, db, store, monkeypatch):
        monkeypatch.setitem(sys.modules, "cryptography", None)
        monkeypatch.setitem(sys.modules, "cryptography.fernet", None)
        with pytest.raises(EncryptionNotConfiguredError, match="install"):
            store.save_credentials(INTERFACE_ID, connected())
        assert token_rows(db) == []

    def test_an_interface_without_credentials_loads_none(self, store):
        assert store.load_credentials(INTERFACE_ID) is None
        assert store.load_oauth_state(INTERFACE_ID) is None

    @pytest.mark.parametrize(
        "provider, load", [("interface", "load_credentials"), ("interface_oauth_state", "load_oauth_state")]
    )
    @pytest.mark.parametrize("token_data", [connected(), {}, {"encrypted": "gAAAAA-not-a-token"}])
    def test_a_row_that_is_plaintext_or_corrupt_is_refused(self, db, store, provider, load, token_data):
        put_token_row(db, token_data, provider)
        with pytest.raises(CredentialStoreError):
            getattr(store, load)(INTERFACE_ID)

    @pytest.mark.parametrize("other_key", ["", generate_encryption_key()], ids=["missing", "wrong"])
    def test_a_missing_or_wrong_key_is_an_error_not_an_empty_result(self, store, monkeypatch, other_key):
        store.save_credentials(INTERFACE_ID, connected())
        monkeypatch.setenv("AGNO_ENCRYPTION_KEY", other_key)
        with pytest.raises(CredentialStoreError):
            store.load_credentials(INTERFACE_ID)

    def test_every_save_is_a_new_generation(self, store):
        first = store.save_credentials(INTERFACE_ID, connected())
        # Saved again as loaded, so the payload names the old generation
        second = store.save_credentials(INTERFACE_ID, first)
        assert first["generation"] and second["generation"] and first["generation"] != second["generation"]
        assert store.load_credentials(INTERFACE_ID) == second

    def test_a_save_the_database_dropped_is_an_error(self, db, store, monkeypatch):
        # The adapters log a failed upsert at debug level and return None
        monkeypatch.setattr(db, "upsert_auth_token", lambda token: None)
        with pytest.raises(CredentialStoreError):
            store.save_credentials(INTERFACE_ID, connected())
        with pytest.raises(CredentialStoreError):
            store.save_oauth_state(INTERFACE_ID, {"state": "s"})

    def test_an_oauth_state_is_encrypted_and_used_once(self, db, store):
        store.save_oauth_state(INTERFACE_ID, {"state": "older"})
        store.save_oauth_state(INTERFACE_ID, {"state": "newer"})
        [row] = token_rows(db)
        assert (row["provider"], row["service"]) == ("interface_oauth_state", INTERFACE_ID)
        assert is_encrypted(row["token_data"])
        assert store.load_credentials(INTERFACE_ID) is None
        assert store.load_oauth_state(INTERFACE_ID)["state"] == "newer"
        assert store.consume_oauth_state(INTERFACE_ID) is True
        assert store.consume_oauth_state(INTERFACE_ID) is False
        assert store.load_oauth_state(INTERFACE_ID) is None

    def test_a_disconnect_deletes_the_credentials_and_the_open_install_link(self, db, store):
        store.disconnect(INTERFACE_ID)
        for interface_id in (INTERFACE_ID, "sales-slack"):
            store.save_credentials(interface_id, connected())
            store.save_oauth_state(interface_id, {"state": "s"})
        store.disconnect(INTERFACE_ID)
        assert {row["service"] for row in token_rows(db)} == {"sales-slack"}

    @pytest.mark.parametrize("kept", ["interface", "interface_oauth_state"])
    def test_a_delete_that_did_not_happen_is_an_error(self, db, store, monkeypatch, kept):
        store.save_credentials(INTERFACE_ID, connected())
        store.save_oauth_state(INTERFACE_ID, {"state": "s"})
        delete = db.delete_auth_token
        # The adapters log a failed delete and return False, as they do when there was nothing to delete
        monkeypatch.setattr(db, "delete_auth_token", lambda provider, *row: provider != kept and delete(provider, *row))
        with pytest.raises(CredentialStoreError):
            store.disconnect(INTERFACE_ID)


@pytest.mark.parametrize(
    "preferences, needed",
    [({}, False), ({"reply_to_thread_after_mention": True}, True), ({"reply_to_mentions_only": False}, True)],
)
def test_answering_without_a_mention_needs_channel_messages(preferences, needed):
    assert SlackInterfacePreferences(**preferences).needs_channel_messages is needed


# ----------------------------------------------------------------- runtime


def publish_interface(db: SqliteDb, interface_id: str = INTERFACE_ID, stage: str = "published", **changes: Any) -> None:
    """Store an interface's config, as a new version when the interface exists."""
    config = {"platform": "slack", "agent_id": "code-agent", "enabled": True, "preferences": {}, **changes}
    if db.get_component(interface_id) is None:
        db.create_component_with_config(
            component_id=interface_id,
            component_type=ComponentType.INTERFACE,
            name=interface_id,
            config=config,
            stage=stage,
        )
    else:
        db.upsert_config(interface_id, config=config, stage=stage)


def publish_agent(db: SqliteDb, instructions: str, agent_id: str = "support", stage: str = "published") -> None:
    Agent(id=agent_id, name="Support", instructions=instructions).save(db=db, stage=stage)


_event_numbers = itertools.count(1)


def slack_event(**fields: Any) -> Dict[str, Any]:
    return make_event_body(team_id=WORKSPACE_ID, **{"event_id": f"Ev{next(_event_numbers)}", **fields})


async def _in_chunks(raw: bytes) -> AsyncIterator[bytes]:
    for start in range(0, len(raw), 65_536):
        yield raw[start : start + 65_536]


class Worker:
    """One AgentOS process serving the stored interfaces, and the requests Slack sends it."""

    def __init__(self, db: SqliteDb, **os_settings: Any):
        os_settings.setdefault("agents", [Agent(id="code-agent", name="Code Agent")])
        self.agent_os = AgentOS(id="test-os", db=db, telemetry=False, **os_settings)
        self.runtime = InterfaceRuntime(self.agent_os, db)
        app = FastAPI()

        @app.post("/hooks/slack/{interface_id}/{kind}")
        async def hook(interface_id: str, kind: str, request: Request):
            return await self.runtime.handle_slack_webhook(interface_id, request)

        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://os")

    async def __aenter__(self) -> "Worker":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.runtime.aclose()
        await self.http.aclose()

    def connect(self, interface_id: str = INTERFACE_ID, **changes: Any) -> None:
        self.runtime.credentials.save_credentials(interface_id, connected(**changes))

    async def send(
        self,
        body: Any,
        kind: str = "events",
        interface_id: str = INTERFACE_ID,
        secret: str = SIGNING_SECRET,
        timestamp: Optional[str] = None,
        without: Optional[str] = None,
        chunked: bool = False,
    ) -> httpx.Response:
        """POST a body signed as Slack signs it: JSON for events, a form `payload=` for interactions."""
        form = kind == "interactions"
        raw = (urlencode({"payload": json.dumps(body)}) if form else json.dumps(body)).encode()
        timestamp = timestamp or str(int(time.time()))
        headers = {
            "Content-Type": "application/x-www-form-urlencoded" if form else "application/json",
            "X-Slack-Request-Timestamp": timestamp,
            "X-Slack-Signature": sign(raw, timestamp, secret),
        }
        if without is not None:
            del headers[without]
        content: Any = _in_chunks(raw) if chunked else raw
        return await self.http.post(f"/hooks/slack/{interface_id}/{kind}", content=content, headers=headers)


class Dispatched(AsyncMock):
    """The Slack handlers that run the agent, replaced so a test sees which bot each request was handed to."""

    async def by(self, worker: Worker, body: Optional[Dict[str, Any]] = None, **send: Any) -> SimpleNamespace:
        """Send one request that must be served, and return the bot token and context it was served with."""
        before = self.call_count
        response = await worker.send(body or slack_event(), **send)
        assert response.status_code == 200, response.text
        deadline = time.monotonic() + 10
        while self.call_count == before and time.monotonic() < deadline:
            await asyncio.sleep(0.005)
        assert self.call_count == before + 1
        _, client, ctx = self.call_args.args
        return SimpleNamespace(token=client.token, ctx=ctx)

    async def not_by(
        self, worker: Worker, body: Optional[Dict[str, Any]] = None, status: int = 403, **send: Any
    ) -> httpx.Response:
        """Send one request that must be answered without running the agent."""
        before = self.call_count
        response = await worker.send(body or slack_event(), **send)
        await asyncio.sleep(0.02)
        assert response.status_code == status, response.text
        assert self.call_count == before
        return response


@pytest.fixture
def dispatched():
    handler = Dispatched()
    with patch(f"{_ROUTER}.handle_message", handler), patch(f"{_ROUTER}.handle_dismiss", handler):
        yield handler


@pytest.fixture
async def worker(db, dispatched):
    """An AgentOS with one connected Slack interface on its code-defined agent."""
    publish_interface(db)
    async with Worker(db) as worker:
        worker.connect()
        yield worker


@pytest.fixture
def closed(monkeypatch) -> List[Slack]:
    """The bots closed so far."""
    bots: List[Slack] = []
    really_close = Slack.aclose

    async def aclose(bot: Slack) -> None:
        bots.append(bot)
        await really_close(bot)

    monkeypatch.setattr(Slack, "aclose", aclose)
    return bots


def reads_of(db: SqliteDb, monkeypatch) -> List[str]:
    """The database reads made from here on."""
    reads: List[str] = []
    for name in ("get_component", "get_config", "get_current_config", "list_components", "get_auth_token"):

        def recorded(*args: Any, _name: str = name, _read: Any = getattr(db, name), **kwargs: Any) -> Any:
            reads.append(_name)
            return _read(*args, **kwargs)

        monkeypatch.setattr(db, name, recorded)
    return reads


CANNOT_BE_SLACK = [
    pytest.param({"without": "X-Slack-Signature"}, id="unsigned"),
    pytest.param({"without": "X-Slack-Request-Timestamp"}, id="no timestamp"),
    pytest.param({"timestamp": "soon"}, id="malformed timestamp"),
    pytest.param({"age": SLACK_TIMESTAMP_MAX_SKEW_SECONDS + 5}, id="stale"),
    pytest.param({"age": -SLACK_TIMESTAMP_MAX_SKEW_SECONDS - 5}, id="from the future"),
    pytest.param({"interface_id": "-not-an-id"}, id="malformed id"),
]


def request_options(options: Dict[str, Any]) -> Dict[str, Any]:
    """Arguments for Worker.send, with an age in seconds turned into the timestamp it means now."""
    options = dict(options)
    if "age" in options:
        options["timestamp"] = str(int(time.time()) - options.pop("age"))
    return options


class TestWebhookRequests:
    async def test_a_signed_event_and_a_click_run_the_target_with_the_stored_token(self, worker, dispatched):
        event = await dispatched.by(worker)
        click = await dispatched.by(worker, make_action_body(ACTION_DISMISS), kind="interactions")
        assert event.token == click.token == BOT_TOKEN
        assert event.ctx.entity is worker.agent_os.agents[0]
        assert event.ctx.runs is click.ctx.runs

    async def test_a_redelivered_event_runs_once(self, worker, dispatched):
        event = slack_event()
        await dispatched.by(worker, event)
        await dispatched.not_by(worker, event, status=200)

    @pytest.mark.parametrize("options", CANNOT_BE_SLACK)
    async def test_a_request_that_cannot_be_slacks_is_refused_unread(
        self, db, worker, dispatched, monkeypatch, options
    ):
        reads = reads_of(db, monkeypatch)
        await dispatched.not_by(worker, **request_options(options))
        assert reads == []

    @pytest.mark.parametrize("chunked", [False, True], ids=["declared length", "chunked"])
    async def test_an_oversized_body_is_refused_unread(self, db, worker, dispatched, monkeypatch, chunked):
        reads = reads_of(db, monkeypatch)
        body = slack_event(text="x" * MAX_SLACK_WEBHOOK_BODY_BYTES)
        await dispatched.not_by(worker, body, status=413, chunked=chunked)
        assert reads == []

    async def test_a_body_that_is_not_text_is_refused(self, worker):
        headers = {"X-Slack-Request-Timestamp": str(int(time.time())), "X-Slack-Signature": "v0=0"}
        refusal = await worker.http.post(f"/hooks/slack/{INTERFACE_ID}/events", content=b"\xff\xfe", headers=headers)
        assert refusal.status_code == 403

    async def test_a_caller_without_the_secret_cannot_tell_what_exists(self, db, worker, dispatched):
        publish_interface(db, "broken-slack", agent_id="no-such-agent")
        publish_interface(db, "disabled-slack", enabled=False)
        publish_interface(db, "pending-slack")
        publish_interface(db, "new-slack")
        for interface_id in ("broken-slack", "disabled-slack"):
            worker.connect(interface_id)
        worker.connect("pending-slack", bot_token=None)
        # With the secret their answers differ
        await dispatched.not_by(worker, interface_id="broken-slack", status=503)
        ack = await dispatched.not_by(worker, interface_id="disabled-slack", status=200)
        assert ack.json() == {"status": "ok"}
        answers = set()
        for known in ("broken-slack", "disabled-slack", "pending-slack", "new-slack", "no-such-slack", INTERFACE_ID):
            refusal = await dispatched.not_by(worker, interface_id=known, secret="another-secret")
            answers.add((refusal.text, str(refusal.headers)))
        assert len(answers) == 1

    async def test_a_message_from_a_shared_channel_is_served(self, worker, dispatched):
        # Slack Connect: the event happened in the other company's workspace, and the installation is still ours
        assert (await dispatched.by(worker, {**slack_event(), "team_id": "T_PARTNER"})).token == BOT_TOKEN

    async def test_a_request_for_a_disabled_interface_is_acked_and_not_run(self, db, worker, dispatched):
        # Slack sends a refused event again for minutes, and it would run once the interface is enabled
        publish_interface(db, enabled=False)
        for kind, body in (("events", slack_event()), ("interactions", make_action_body(ACTION_DISMISS))):
            ack = await dispatched.not_by(worker, body, kind=kind, status=200)
            assert ack.json() == {"status": "ok"}
        publish_interface(db, enabled=True)
        await dispatched.by(worker)

    async def test_an_interface_that_is_a_draft_or_archived_is_refused(self, db, worker, dispatched):
        publish_interface(db, "draft-slack", stage="draft")
        worker.connect("draft-slack")
        await dispatched.not_by(worker, interface_id="draft-slack")
        db.delete_component(INTERFACE_ID)
        await dispatched.not_by(worker)

    async def test_another_kind_of_component_is_not_an_interface(self, db, worker, dispatched):
        db.create_component_with_config(
            component_id="support",
            component_type=ComponentType.AGENT,
            name="Support",
            config={"platform": "slack", "agent_id": "code-agent"},
            stage="published",
        )
        worker.connect("support")
        await dispatched.not_by(worker, interface_id="support")

    async def test_without_the_slack_extra_it_is_refused_and_logged(self, worker, dispatched, monkeypatch, caplog):
        # Another server connected it, and this one shares the database
        monkeypatch.setitem(sys.modules, _ROUTER, None)
        await dispatched.not_by(worker)
        assert f"'{INTERFACE_ID}' is not served" in caplog.text
        _, _, status, detail = worker.runtime.inspect(worker.runtime.db.get_component(INTERFACE_ID))
        assert status == "error" and _ROUTER in detail


class TestUrlCheck:
    """Slack's check of the events URL, which it can make before the signing secret is stored."""

    CHECK = {"type": "url_verification", "token": "legacy", "challenge": "abc123"}

    @pytest.mark.parametrize("interface_id", [INTERFACE_ID, "no-such-slack"])
    @pytest.mark.parametrize("secret", [SIGNING_SECRET, "a-secret-not-stored-yet"])
    async def test_it_is_answered_without_reading_anything(
        self, db, worker, dispatched, monkeypatch, interface_id, secret
    ):
        reads = reads_of(db, monkeypatch)
        answer = await dispatched.not_by(worker, self.CHECK, interface_id=interface_id, secret=secret, status=200)
        assert answer.json() == {"challenge": "abc123"}
        assert reads == []

    @pytest.mark.parametrize("options", CANNOT_BE_SLACK)
    async def test_it_must_look_like_slacks(self, worker, dispatched, options):
        refusal = await dispatched.not_by(worker, self.CHECK, **request_options(options))
        assert "abc123" not in refusal.text

    @pytest.mark.parametrize(
        "body",
        [
            {"type": "url_verification"},
            {"type": "url_verification", "challenge": {"html": "abc123"}},
            {"type": "event_callback", "challenge": "abc123", "event": {"type": "url_verification"}},
            [{"type": "url_verification", "challenge": "abc123"}],
            "url_verification",
        ],
    )
    async def test_nothing_else_is_answered_without_a_signature(self, worker, dispatched, body):
        refusal = await dispatched.not_by(worker, body, secret="another-secret")
        assert "abc123" not in refusal.text


class TestCredentialsNeverComeFromTheEnvironment:
    async def test_without_stored_credentials(self, db, dispatched):
        publish_interface(db)
        async with Worker(db) as worker:
            for secret in (ENV_SIGNING_SECRET, SIGNING_SECRET):
                await dispatched.not_by(worker, secret=secret)

    @pytest.mark.parametrize("missing", ["bot_token", "signing_secret"])
    @pytest.mark.parametrize("value", [None, ""])
    async def test_with_half_of_them_stored(self, db, dispatched, missing, value):
        publish_interface(db)
        async with Worker(db) as worker:
            worker.connect(**{missing: value})
            for secret in (ENV_SIGNING_SECRET, SIGNING_SECRET, ""):
                await dispatched.not_by(worker, secret=secret)
            # Served as soon as the install is done
            worker.connect()
            assert (await dispatched.by(worker)).token == BOT_TOKEN

    @pytest.mark.parametrize("problem", ["plaintext", "wrong key", "no key"])
    async def test_with_credentials_that_cannot_be_read(self, db, key, dispatched, monkeypatch, problem):
        publish_interface(db)
        creds = connected(generation="g1")
        encrypted_with = generate_encryption_key() if problem == "wrong key" else key
        put_token_row(db, creds if problem == "plaintext" else encrypt_dict(creds, key=encrypted_with))
        if problem == "no key":
            monkeypatch.delenv("AGNO_ENCRYPTION_KEY")
        async with Worker(db) as worker:
            for secret in (ENV_SIGNING_SECRET, SIGNING_SECRET):
                await dispatched.not_by(worker, secret=secret)


class TestChangesApplyWithoutARestart:
    async def test_an_interface_added_after_start_is_served(self, db, dispatched):
        async with Worker(db) as worker:
            await dispatched.not_by(worker)
            publish_interface(db)
            worker.connect()
            assert (await dispatched.by(worker)).token == BOT_TOKEN

    async def test_rotated_credentials(self, worker, dispatched):
        await dispatched.by(worker)
        worker.connect(signing_secret="rotated-secret", bot_token="xoxb-rotated")
        await dispatched.not_by(worker, secret=SIGNING_SECRET)
        assert (await dispatched.by(worker, secret="rotated-secret")).token == "xoxb-rotated"

    async def test_an_edited_config(self, db, worker, dispatched):
        before = await dispatched.by(worker)
        publish_interface(db, preferences={"loading_text": "On it", "reply_to_mentions_only": False})
        after = await dispatched.by(worker)
        assert before.ctx.loading_text != "On it" and before.ctx.reply_to_mentions_only is True
        assert (after.ctx.loading_text, after.ctx.reply_to_mentions_only) == ("On it", False)

    async def test_a_draft_edit_waits_until_it_is_published(self, db, worker, dispatched):
        publish_interface(db, stage="draft", preferences={"loading_text": "Not yet"})
        assert (await dispatched.by(worker)).ctx.loading_text != "Not yet"

    async def test_a_republished_target(self, db, worker, dispatched):
        publish_agent(db, "v1")
        publish_interface(db, agent_id="support")
        loaded = (await dispatched.by(worker)).ctx.entity
        assert loaded.instructions == "v1"
        publish_agent(db, "v2 draft", stage="draft")
        # Nothing it serves changed, so it is not loaded again
        assert (await dispatched.by(worker)).ctx.entity is loaded
        publish_agent(db, "v2")
        assert (await dispatched.by(worker)).ctx.entity.instructions == "v2"

    async def test_a_target_deleted_and_created_again(self, db, worker, dispatched, monkeypatch):
        publish_agent(db, "first")
        publish_interface(db, agent_id="support")
        assert (await dispatched.by(worker)).ctx.entity.instructions == "first"
        db.delete_component("support", hard_delete=True)
        later = time.time() + 60
        with monkeypatch.context() as patched:
            patched.setattr(time, "time", lambda: later)
            publish_agent(db, "second")
        # Its ID and version are the same as before
        assert db.get_component("support")["current_version"] == 1
        assert (await dispatched.by(worker)).ctx.entity.instructions == "second"

    async def test_simultaneous_first_events_share_one_bot(self, db, dispatched):
        # A stored target takes long enough to load for the requests to overlap
        publish_agent(db, "v1")
        publish_interface(db, agent_id="support")
        async with Worker(db) as worker:
            worker.connect()
            answers = await asyncio.gather(*(worker.send(slack_event()) for _ in range(5)))
            assert [answer.status_code for answer in answers] == [200] * 5
            await asyncio.sleep(0.05)
        assert len({id(call.args[2].runs) for call in dispatched.call_args_list}) == 1


class TestReplacingABot:
    @pytest.mark.parametrize("edit", ["config", "credentials", "target republished"])
    async def test_an_edit_keeps_the_runs_in_flight(self, db, worker, dispatched, closed, edit):
        publish_agent(db, "v1")
        publish_interface(db, agent_id="support")
        event = slack_event()
        before = await dispatched.by(worker, event)
        if edit == "config":
            publish_interface(db, agent_id="support", preferences={"loading_text": "On it"})
        elif edit == "credentials":
            worker.connect(bot_token="xoxb-rotated")
        else:
            publish_agent(db, "v2")
        # Sent again by Slack after the edit, the event is still a duplicate
        await dispatched.not_by(worker, event, status=200)
        after = await dispatched.by(worker)
        assert after.ctx.runs is before.ctx.runs
        assert closed == []

    async def test_a_new_target_closes_the_old_bot(self, db, worker, dispatched, closed):
        # A paused approval is resolved by the target of the interface, so the new one cannot take the old runs over
        publish_agent(db, "v1")
        event = slack_event()
        before = await dispatched.by(worker, event)
        publish_interface(db, agent_id="support")
        await dispatched.not_by(worker, event, status=200)
        after = await dispatched.by(worker)
        assert after.ctx.entity.id == "support" and after.ctx.runs is not before.ctx.runs
        assert len(closed) == 1 and closed[0].ctx.runs is before.ctx.runs

    @pytest.mark.parametrize(
        "change, status",
        [
            pytest.param(lambda db, _: publish_interface(db, agent_id="support", enabled=False), 200, id="disabled"),
            pytest.param(lambda _, store: store.disconnect(INTERFACE_ID), 403, id="disconnected"),
            pytest.param(lambda db, _: db.delete_component(INTERFACE_ID), 403, id="deleted"),
            pytest.param(lambda db, _: db.delete_component("support"), 503, id="target archived"),
        ],
    )
    async def test_a_bot_that_may_not_answer_any_more_is_closed(
        self, db, worker, dispatched, closed, tmp_path, change, status
    ):
        publish_agent(db, "v1")
        publish_interface(db, agent_id="support")
        served = await dispatched.by(worker)
        # The change is made by another process
        elsewhere = SqliteDb(db_file=str(tmp_path / "os.db"))
        change(elsewhere, InterfaceCredentialStore(elsewhere))
        await dispatched.not_by(worker, status=status)
        assert len(closed) == 1 and closed[0].ctx.runs is served.ctx.runs

    async def test_the_old_bot_finishes_in_the_background_and_shutdown_waits_for_it(self, db, worker, dispatched):
        publish_agent(db, "v1")
        await dispatched.by(worker)
        may_finish, finished = asyncio.Event(), []

        async def slow_close(bot: Slack) -> None:
            await may_finish.wait()
            finished.append(bot)

        with patch.object(Slack, "aclose", slow_close):
            publish_interface(db, agent_id="support")
            served = await asyncio.wait_for(dispatched.by(worker), timeout=20)
            assert served.ctx.entity.id == "support" and finished == []
            shutdown = asyncio.create_task(worker.runtime.aclose())
            await asyncio.sleep(0.02)
            assert not shutdown.done()
            may_finish.set()
            await asyncio.wait_for(shutdown, timeout=20)
        assert len(finished) == 2


class TestLifecycle:
    async def test_one_broken_interface_does_not_stop_the_others(self, db, worker, dispatched):
        publish_interface(db, "broken-slack", agent_id="no-such-agent")
        worker.connect("broken-slack")
        await dispatched.not_by(worker, status=503, interface_id="broken-slack")
        assert (await dispatched.by(worker)).token == BOT_TOKEN

    async def test_shutdown_closes_every_bot(self, db, dispatched, closed):
        async with Worker(db) as worker:
            for interface_id in (INTERFACE_ID, "sales-slack"):
                publish_interface(db, interface_id)
                worker.connect(interface_id)
                await dispatched.by(worker, interface_id=interface_id)
        assert len({id(bot) for bot in closed}) == len(closed) == 2

    async def test_nothing_the_runtime_holds_prints_a_secret(self, worker, dispatched, key):
        served = await dispatched.by(worker)
        printed = " ".join(repr(held) for held in (vars(worker.runtime), vars(worker.runtime.credentials), served.ctx))
        assert INTERFACE_ID in printed
        assert [secret for secret in (*SECRETS, key) if secret in printed] == []


class TestSenders:
    async def test_with_a_user_directory_each_sender_is_checked_as_their_own_user(self, db, dispatched):
        publish_interface(db)
        async with Worker(db, user_directory=True) as worker:
            worker.connect()
            ctx = (await dispatched.by(worker)).ctx
        assert ctx.authorize_senders is True and ctx.resolve_user_identity is True

    async def test_no_managed_interface_gets_roles_or_approvers(self, worker, dispatched):
        ctx = (await dispatched.by(worker)).ctx
        assert (ctx.users, ctx.default_role, ctx.approvers, ctx.company) == (None, None, None, None)


class TestTargets:
    def test_code_defined_targets_are_served_as_they_are(self, db):
        agent = Agent(id="code-agent", name="Code Agent")
        team = Team(id="code-team", name="Code Team", members=[Agent(id="member", name="Member")])
        workflow = Workflow(id="code-workflow", name="Code Workflow", steps=[agent])
        runtime = Worker(db, agents=[agent], teams=[team], workflows=[workflow]).runtime
        # The code-defined agent wins over a stored one with its id
        publish_agent(db, "stored", agent_id="code-agent")
        for field, target in (("agent_id", agent), ("team_id", team), ("workflow_id", workflow)):
            config = InterfaceConfig(platform="slack", **{field: target.id})
            runtime.require_target(config)
            assert runtime.resolve_target(config) is target

    @pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
    def test_a_stored_target_is_served_at_its_published_version(self, db, kind):
        def publish(description: str, stage: str = "published") -> None:
            helper = Agent(id="helper", name="Helper")
            component = {
                "agent": Agent(id="support", name="Support", description=description),
                "team": Team(id="support", name="Support", description=description, members=[helper]),
                "workflow": Workflow(
                    id="support", name="Support", description=description, steps=[Step(name="answer", agent=helper)]
                ),
            }[kind]
            component.save(db=db, stage=stage)

        runtime = Worker(db).runtime
        config = InterfaceConfig(platform="slack", **{f"{kind}_id": "support"})

        def served() -> Tuple[Optional[str], str]:
            return runtime.resolve_target(config).description, runtime.require_target(config)

        publish("v1")
        first = served()
        publish("v2 draft", stage="draft")
        unchanged = served()
        publish("v2")
        second = served()
        assert (first[0], second[0]) == ("v1", "v2")
        assert unchanged == first and second[1] != first[1]

    def test_a_stored_team_keeps_the_members_it_was_published_with(self, db):
        # Why the version of the team alone says when to load it again
        helper = Agent(id="helper", name="Helper", description="v1")
        Team(id="support", name="Support", members=[helper]).save(db=db, stage="published")
        runtime = Worker(db).runtime
        config = InterfaceConfig(platform="slack", team_id="support")
        revision = runtime.require_target(config)
        Agent(id="helper", name="Helper", description="v2").save(db=db, stage="published")
        assert runtime.require_target(config) == revision
        assert runtime.resolve_target(config).members[0].description == "v1"

    @pytest.mark.parametrize("isolated", [True, False])
    def test_a_stored_agent_keeps_users_files_apart_when_the_os_does(self, db, isolated):
        Agent(id="support", name="Support", filesystem=True).save(db=db, stage="published")
        runtime = Worker(db, user_isolation=isolated).runtime
        target = runtime.resolve_target(InterfaceConfig(platform="slack", agent_id="support"))
        assert target.filesystem_instance.user_scoped is isolated

    @pytest.mark.parametrize(
        "target",
        [
            pytest.param({"agent_id": "no-such-agent"}, id="missing"),
            pytest.param({"agent_id": "drafted"}, id="never published"),
            pytest.param({"agent_id": "archived"}, id="archived"),
            pytest.param({"team_id": "support"}, id="another type"),
            pytest.param({"agent_id": INTERFACE_ID}, id="an interface"),
            pytest.param({"agent_id": "per-request"}, id="factory"),
        ],
    )
    def test_a_target_that_cannot_be_served_is_refused(self, db, target):
        publish_agent(db, "v1")
        publish_agent(db, "v1", agent_id="drafted", stage="draft")
        publish_agent(db, "v1", agent_id="archived")
        db.delete_component("archived")
        publish_interface(db)
        factory = AgentFactory(id="per-request", db=db, factory=lambda ctx: Agent(name="Per request"))
        runtime = Worker(db, agents=[Agent(id="code-agent", name="Code Agent"), factory]).runtime
        config = InterfaceConfig(platform="slack", **target)
        for check in (runtime.require_target, runtime.resolve_target):
            with pytest.raises(ValueError):
                check(config)


class Answer(BaseModel):
    text: str


class TestStatus:
    def status_of(self, worker: Worker) -> Tuple[str, Optional[str]]:
        _, _, status, detail = worker.runtime.inspect(worker.runtime.db.get_component(INTERFACE_ID))
        return status, detail

    @pytest.mark.parametrize(
        "creds, changes, expected",
        [
            (connected(), {}, "connected"),
            (connected(bot_token=None), {}, "pending_oauth"),
            (connected(signing_secret=""), {}, "pending_oauth"),
            (None, {}, "disconnected"),
            (connected(), {"enabled": False}, "disabled"),
        ],
    )
    def test_it_says_whether_the_interface_answers(self, db, creds, changes, expected):
        publish_interface(db, **changes)
        worker = Worker(db)
        if creds is not None:
            worker.connect(**creds)
        assert self.status_of(worker) == (expected, None)

    def test_it_names_a_target_that_is_missing(self, db):
        publish_interface(db, agent_id="no-such-agent")
        worker = Worker(db)
        worker.connect()
        status, detail = self.status_of(worker)
        assert status == "error" and "no-such-agent" in detail

    def test_unreadable_credentials_are_an_error(self, db, monkeypatch):
        publish_interface(db)
        worker = Worker(db)
        worker.connect()
        monkeypatch.setenv("AGNO_ENCRYPTION_KEY", generate_encryption_key())
        status, detail = self.status_of(worker)
        assert status == "error" and detail

    async def test_an_invalid_stored_config_is_an_error_that_does_not_repeat_it(self, db, worker, dispatched):
        publish_interface(db, preferences={"bot_token": BOT_TOKEN})
        await dispatched.not_by(worker)
        status, detail = self.status_of(worker)
        assert status == "error" and "bot_token" in detail and BOT_TOKEN not in detail

    @pytest.mark.parametrize(
        "fix",
        [
            pytest.param(lambda db: publish_agent(db, "fixed"), id="target fixed"),
            pytest.param(lambda db: publish_interface(db, agent_id="code-agent"), id="another target"),
        ],
    )
    async def test_a_target_that_does_not_load_is_an_error_until_it_is_fixed(self, db, worker, dispatched, fix):
        # A published agent can still name something this process does not have, which shows when it is loaded
        Agent(id="support", name="Support", output_schema=Answer).save(db=db, stage="published")
        publish_interface(db, agent_id="support")
        await dispatched.not_by(worker, status=503)
        status, detail = self.status_of(worker)
        assert status == "error" and "Answer" in detail
        fix(db)
        assert self.status_of(worker) == ("connected", None)
        await dispatched.by(worker)
        assert self.status_of(worker) == ("connected", None)
