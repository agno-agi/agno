"""Automated Slack setup: the app manifest, app creation, the OAuth callback and the bot token check.

Slack's Web API is faked at the HTTP layer. Every result, refusal and log line is checked for the secrets the setup
handles.
"""

import asyncio
import json
import re
import time
import traceback
from contextlib import contextmanager
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

pytest.importorskip("slack_bolt", reason="slack_bolt not installed")
pytest.importorskip("cryptography", reason="cryptography not installed")

from fastapi import HTTPException

from agno.db.sqlite import SqliteDb
from agno.os.interfaces.managed import (
    CredentialStoreError,
    EncryptionNotConfiguredError,
    InterfaceCredentialStore,
)
from agno.os.interfaces.slack.provisioning import (
    SlackProvisioningError,
    build_create_app_url,
    build_slack_manifest,
    complete_slack_oauth,
    provision_slack_app,
    resolve_public_url,
    verify_slack_bot_token,
)
from agno.utils.encryption import generate_encryption_key

from .conftest import capture_agno_logs

INTERFACE_ID = "support-slack"
PUBLIC_URL = "https://os.example.com"
EVENTS_URL = "https://os.example.com/hooks/slack/support-slack/events"
INTERACTIONS_URL = "https://os.example.com/hooks/slack/support-slack/interactions"
CALLBACK_URL = "https://os.example.com/hooks/slack/oauth/callback"
APP_ID = "A0FIRST"
CONFIGURATION_TOKEN = "xoxe.xoxp-1-configuration-token"
CLIENT_SECRET = "client-secret-value"
SIGNING_SECRET = "signing-secret-value"
BOT_TOKEN = "xoxb-installed-bot-token"
SECRETS = (CONFIGURATION_TOKEN, CLIENT_SECRET, SIGNING_SECRET, BOT_TOKEN)

CREATE, UPDATE, EXCHANGE = "apps.manifest.create", "apps.manifest.update", "oauth.v2.access"


def secrets_in(printed: str) -> List[str]:
    return [secret for secret in SECRETS if secret in printed]


def created(app_id: str = APP_ID, **changes: Any) -> Dict[str, Any]:
    return {
        "ok": True,
        "app_id": app_id,
        "credentials": {
            "client_id": f"client-of-{app_id}",
            "client_secret": CLIENT_SECRET,
            "verification_token": "legacy",
            "signing_secret": SIGNING_SECRET,
        },
        "oauth_authorize_url": "https://slack.com/oauth/v2/authorize?client_id=x&scope=chat:write",
        **changes,
    }


def installed(**changes: Any) -> Dict[str, Any]:
    return {
        "ok": True,
        "app_id": APP_ID,
        "access_token": BOT_TOKEN,
        "token_type": "bot",
        "scope": "chat:write",
        "bot_user_id": "U0BOT",
        "team": {"id": "T0ACME", "name": "Acme"},
        "enterprise": None,
        "is_enterprise_install": False,
        "authed_user": {"id": "U0ADMIN"},
        **changes,
    }


def refusal_of(error: str, **changes: Any) -> Dict[str, Any]:
    """An ok:false reply that repeats every secret, so only the error code may be passed on."""
    return {"ok": False, "error": error, "response_metadata": {"messages": list(SECRETS)}, **changes}


class SlackApi:
    """Slack's Web API as the setup uses it. Replies can be queued per method, and every call is recorded."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, Dict[str, Any]]] = []
        self.requests: List[httpx.Request] = []
        self.during: Dict[str, Callable[[], Any]] = {}
        self._queued: Dict[str, List[Any]] = {}
        self._usual: Dict[str, Dict[str, Any]] = {
            CREATE: created(),
            UPDATE: {"ok": True, "app_id": APP_ID, "permissions_updated": False},
            EXCHANGE: installed(),
            "auth.test": {"ok": True, "team": "Acme", "team_id": "T0ACME", "user_id": "U0BOT", "bot_id": "B0BOT"},
            "bots.info": {"ok": True, "bot": {"id": "B0BOT", "app_id": APP_ID, "user_id": "U0BOT"}},
        }
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(self._answer))

    def replies(self, method: str, *replies: Any) -> None:
        self._queued.setdefault(method, []).extend(replies)

    @property
    def methods(self) -> List[str]:
        return [method for method, _ in self.calls]

    def sent(self, method: str) -> Dict[str, Any]:
        """The parameters of the one call made to a method."""
        [params] = [params for name, params in self.calls if name == method]
        return params

    def _answer(self, request: httpx.Request) -> httpx.Response:
        assert (request.url.scheme, request.url.host) == ("https", "slack.com")
        method = request.url.path.replace("/api/", "")
        body = request.content.decode()
        if "json" in request.headers.get("content-type", ""):
            params = json.loads(body)
        else:
            query = body or request.url.query.decode()
            params = {name: values[0] for name, values in parse_qs(query).items()}
        self.requests.append(request)
        self.calls.append((method, params))
        if method in self.during:
            self.during.pop(method)()
        queued = self._queued.get(method)
        reply = queued.pop(0) if queued else self._usual[method]
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    async def refuse(self: Any, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"network call to {request.url.host}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)


@pytest.fixture(autouse=True)
def _no_secret_is_logged(caplog, monkeypatch):
    """Every test also checks its own log lines."""
    logged = capture_agno_logs(caplog, monkeypatch)
    yield
    assert secrets_in(logged()) == []


@pytest.fixture
def db(tmp_path, monkeypatch) -> SqliteDb:
    monkeypatch.setenv("AGNO_ENCRYPTION_KEY", generate_encryption_key())
    return SqliteDb(db_file=str(tmp_path / "os.db"))


@pytest.fixture
def store(db) -> InterfaceCredentialStore:
    return InterfaceCredentialStore(db)


@pytest.fixture
def slack() -> SlackApi:
    return SlackApi()


@contextmanager
def refused(status: Optional[int] = None, mentions: str = ""):
    """The setup refuses with a SlackProvisioningError, and nothing printed about it holds a secret."""
    with pytest.raises(SlackProvisioningError) as caught:
        yield
    error = caught.value
    printed = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    assert secrets_in(f"{printed} {error!r} {error.detail}") == []
    assert status is None or error.status_code == status
    assert mentions in error.detail


async def provision(
    store: InterfaceCredentialStore,
    slack: SlackApi,
    configuration_token: Optional[str] = CONFIGURATION_TOKEN,
    interface_id: str = INTERFACE_ID,
) -> Dict[str, Any]:
    result = await provision_slack_app(
        store,
        interface_id,
        public_url=PUBLIC_URL,
        app_name="Support",
        configuration_token=configuration_token,
        http_client=slack.http,
    )
    assert secrets_in(json.dumps(result)) == []
    return result


async def complete(
    store: InterfaceCredentialStore, slack: SlackApi, state: str, code: str = "code-1"
) -> Dict[str, Any]:
    result = await complete_slack_oauth(store, code=code, state=state, http_client=slack.http)
    assert secrets_in(json.dumps(result)) == []
    return result


async def connect(store: InterfaceCredentialStore, slack: SlackApi) -> None:
    await complete(store, slack, state_of(await provision(store, slack)))
    slack.calls.clear()


def authorize_params(result: Dict[str, Any]) -> Dict[str, str]:
    return {name: values[0] for name, values in parse_qs(urlsplit(result["authorize_url"]).query).items()}


def state_of(result: Dict[str, Any]) -> str:
    return authorize_params(result)["state"]


def credentials(store: InterfaceCredentialStore) -> Dict[str, Any]:
    stored = store.load_credentials(INTERFACE_ID)
    assert stored is not None
    return stored


# ----------------------------------------------------------------- public URL


class TestPublicUrl:
    @pytest.mark.parametrize(
        "url, base",
        [
            ("https://os.example.com", "https://os.example.com"),
            ("https://os.example.com/", "https://os.example.com"),
            ("https://os.example.com:8443", "https://os.example.com:8443"),
            ("https://example.com/agents/", "https://example.com/agents"),
        ],
    )
    def test_a_public_https_url_is_kept_without_its_trailing_slash(self, monkeypatch, url, base):
        monkeypatch.setenv("AGENTOS_URL", url)
        assert resolve_public_url() == base

    @pytest.mark.parametrize(
        "url",
        [
            None,
            "",
            "http://os.example.com",
            "os.example.com",
            "ftp://os.example.com",
            "https://",
            "https://os.example.com:port",
            "https://[::1",
            "https://localhost",
            "https://LOCALHOST:7777",
            "https://localhost.",
            "https://agentos",
            "https://agentos.internal",
            "https://127.0.0.1",
            "https://[::1]",
            "https://0.0.0.0",
            "https://192.168.1.4",
            "https://mac.local",
            "https://os.example.com?next=1",
            "https://os.example.com#top",
        ],
    )
    def test_a_url_slack_cannot_call_is_refused_by_the_name_of_its_setting(self, monkeypatch, url):
        monkeypatch.delenv("AGENTOS_URL", raising=False)
        if url is not None:
            monkeypatch.setenv("AGENTOS_URL", url)
        with refused(400, mentions="AGENTOS_URL"):
            resolve_public_url()

    def test_a_password_in_the_url_is_refused_and_not_repeated(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_URL", "https://admin:hunter2@os.example.com")
        with pytest.raises(SlackProvisioningError) as refusal:
            resolve_public_url()
        assert "hunter2" not in f"{refusal.value} {refusal.value!r} {refusal.value.detail}"


# ----------------------------------------------------------------- manifest


class TestManifest:
    def test_it_points_at_the_os(self):
        manifest = build_slack_manifest(PUBLIC_URL, INTERFACE_ID, "Support")
        settings = manifest["settings"]
        assert settings["event_subscriptions"]["request_url"] == EVENTS_URL
        assert settings["interactivity"] == {"is_enabled": True, "request_url": INTERACTIONS_URL}
        assert manifest["oauth_config"]["redirect_urls"] == [CALLBACK_URL]
        assert "YOUR-URL" not in json.dumps(manifest)

    def test_a_public_url_with_a_path_keeps_it(self):
        manifest = build_slack_manifest("https://example.com/agents", INTERFACE_ID, "Support")
        events_url = manifest["settings"]["event_subscriptions"]["request_url"]
        assert events_url == "https://example.com/agents/hooks/slack/support-slack/events"

    def test_following_threads_subscribes_to_channel_messages(self):
        def events(**options: Any) -> List[str]:
            manifest = build_slack_manifest(PUBLIC_URL, INTERFACE_ID, "Support", **options)
            return manifest["settings"]["event_subscriptions"]["bot_events"]

        following = events(include_channel_messages=True)
        usual = events()
        added = {"message.channels", "message.groups", "message.mpim"}
        assert "app_mention" in usual and not added & set(usual)
        assert sorted(following) == sorted([*usual, *added])

    @pytest.mark.parametrize(
        "name, app_name, bot_name",
        [
            ("Support", "Support", "Support"),
            ("  Support ", "Support", "Support"),
            ("Support & Sales #1", "Support & Sales #1", "Support Sales 1"),
            ("Bob's v2.0 help_desk-bot", "Bob's v2.0 help_desk-bot", "Bobs v2.0 help_desk-bot"),
            ("Caf\u00e9 S\u00e3o", "Caf\u00e9 S\u00e3o", "Cafe Sao"),
            ("My SLACK Helper", "My SLACK Helper", "My Helper"),
            ("Slack", "Slack", "Agno Agent"),
            ("\u30b5\u30dd\u30fc\u30c8", "\u30b5\u30dd\u30fc\u30c8", "Agno Agent"),
            ("  ", "Agno Agent", "Agno Agent"),
            ("", "Agno Agent", "Agno Agent"),
        ],
    )
    def test_the_bot_name_keeps_only_what_slack_accepts(self, name, app_name, bot_name):
        manifest = build_slack_manifest(PUBLIC_URL, INTERFACE_ID, name)
        assert manifest["display_information"]["name"] == app_name
        assert manifest["features"]["bot_user"]["display_name"] == bot_name

    def test_a_long_name_is_cut_to_slacks_limit(self):
        manifest = build_slack_manifest(PUBLIC_URL, INTERFACE_ID, "Customer support and escalation in Europe")
        assert manifest["display_information"]["name"] == "Customer support and escalation in"
        assert manifest["features"]["bot_user"]["display_name"] == "Customer support and escalation in"

    def test_the_create_link_carries_the_manifest(self):
        manifest = build_slack_manifest(PUBLIC_URL, INTERFACE_ID, "Support & Sales #1")
        link = urlsplit(build_create_app_url(manifest))
        params = parse_qs(link.query)
        assert (link.scheme, link.netloc, link.path) == ("https", "api.slack.com", "/apps")
        assert params["new_app"] == ["1"] and json.loads(params["manifest_json"][0]) == manifest


# ----------------------------------------------------------------- app creation


class TestCreatingTheApp:
    async def test_one_call_creates_the_app_with_its_events(self, store, slack):
        result = await provision(store, slack)
        assert slack.methods == [CREATE]
        assert json.loads(slack.sent(CREATE)["manifest"]) == build_slack_manifest(PUBLIC_URL, INTERFACE_ID, "Support")
        assert set(result) == {"app_id", "authorize_url"} and result["app_id"] == APP_ID
        stored = credentials(store)
        assert (stored["app_id"], stored["client_id"]) == (APP_ID, f"client-of-{APP_ID}")
        assert (stored["client_secret"], stored["signing_secret"]) == (CLIENT_SECRET, SIGNING_SECRET)
        assert not stored.get("bot_token")

    async def test_the_link_opens_slacks_install_screen(self, store, slack):
        result = await provision(store, slack)
        link = urlsplit(result["authorize_url"])
        assert (link.scheme, link.netloc, link.path) == ("https", "slack.com", "/oauth/v2/authorize")
        params = authorize_params(result)
        assert (params["client_id"], params["redirect_uri"]) == (f"client-of-{APP_ID}", CALLBACK_URL)
        manifest = json.loads(slack.sent(CREATE)["manifest"])
        assert params["scope"].split(",") == manifest["oauth_config"]["scopes"]["bot"]
        assert re.fullmatch(rf"{INTERFACE_ID}\.[0-9a-f]{{64}}", params["state"])

    async def test_the_configuration_token_is_used_and_not_kept(self, store, slack):
        await provision(store, slack)
        [request] = slack.requests
        assert request.headers["authorization"] == f"Bearer {CONFIGURATION_TOKEN}"
        assert CONFIGURATION_TOKEN not in str(request.url) + request.content.decode()
        kept = [credentials(store), store.load_oauth_state(INTERFACE_ID)]
        assert CONFIGURATION_TOKEN not in json.dumps(kept)

    async def test_the_state_is_unreadable_in_the_database_and_expires_in_fifteen_minutes(self, db, store, slack):
        state = state_of(await provision(store, slack))
        row = db.get_auth_token("interface_oauth_state", None, INTERFACE_ID)
        assert state.rpartition(".")[2] not in json.dumps(row, default=str)
        assert 890 <= store.load_oauth_state(INTERFACE_ID)["expires_at"] - time.time() <= 901

    @pytest.mark.parametrize("token", [None, "", "  "])
    async def test_a_first_setup_needs_a_configuration_token(self, store, slack, token):
        with refused(400, mentions="configuration token"):
            await provision(store, slack, configuration_token=token)
        assert slack.calls == [] and store.load_credentials(INTERFACE_ID) is None

    async def test_a_token_with_characters_no_token_has_is_refused(self, store, slack):
        with pytest.raises(SlackProvisioningError) as refusal:
            await provision(store, slack, configuration_token="xoxe-caf\u00e9")
        assert refusal.value.status_code == 400 and "caf" not in refusal.value.detail
        assert slack.calls == [] and store.load_credentials(INTERFACE_ID) is None

    async def test_an_interface_id_that_would_break_the_urls_is_refused(self, store, slack):
        with refused(400):
            await provision(store, slack, interface_id="support/../sales")
        assert slack.calls == []

    async def test_no_app_is_created_without_an_encryption_key(self, store, slack, monkeypatch):
        monkeypatch.delenv("AGNO_ENCRYPTION_KEY")
        with pytest.raises(EncryptionNotConfiguredError):
            await provision(store, slack)
        assert slack.calls == []

    async def test_a_save_the_database_dropped_stops_the_setup(self, db, store, slack, monkeypatch):
        monkeypatch.setattr(db, "upsert_auth_token", lambda token: None)
        with pytest.raises(CredentialStoreError):
            await provision(store, slack)

    @pytest.mark.parametrize(
        "reply, status, mentions",
        [
            pytest.param(httpx.Response(429, headers={"Retry-After": "30"}), 429, "30 seconds", id="rate limited"),
            pytest.param(refusal_of("invalid_auth"), 400, "invalid_auth", id="refused"),
            pytest.param(refusal_of(" ".join(SECRETS)), 400, "", id="refused without an error code"),
            pytest.param(httpx.Response(502, text=" ".join(SECRETS)), 502, "", id="bad gateway"),
            pytest.param(httpx.Response(200, text=" ".join(SECRETS)), 502, "", id="not JSON"),
            pytest.param(httpx.Response(200, json=[*SECRETS]), 502, "", id="not an object"),
            pytest.param(httpx.ConnectError("no route"), 502, "", id="unreachable"),
            pytest.param(httpx.ReadTimeout("slow"), 502, "", id="timed out"),
            pytest.param(created(app_id=""), 502, "app_id", id="no app id"),
            pytest.param(
                created(credentials={"client_id": "c", "client_secret": CLIENT_SECRET}),
                502,
                "signing_secret",
                id="no signing secret",
            ),
            pytest.param(created(credentials=None), 502, "client_id", id="no credentials"),
        ],
    )
    async def test_a_failed_create_is_explained_and_stores_nothing(self, store, slack, reply, status, mentions):
        slack.replies(CREATE, reply)
        with refused(status, mentions):
            await provision(store, slack)
        assert slack.methods == [CREATE]
        assert store.load_credentials(INTERFACE_ID) is None
        assert store.load_oauth_state(INTERFACE_ID) is None

    async def test_a_refused_manifest_says_what_slack_refused(self, store, slack):
        problems = [
            {"message": "must be shorter than 36 characters", "pointer": "/display_information/name"},
            {"message": "is not a valid URL", "pointer": "/settings/interactivity/request_url"},
        ]
        slack.replies(CREATE, refusal_of("invalid_manifest", errors=problems))
        with pytest.raises(SlackProvisioningError) as refusal:
            await provision(store, slack)
        for problem in problems:
            assert problem["pointer"] in refusal.value.detail and problem["message"] in refusal.value.detail


class TestSettingUpAnAppThatExists:
    @pytest.fixture(params=["pending", "connected"])
    async def app(self, request, store, slack) -> Dict[str, Any]:
        """The stored credentials of an app that was created before, and maybe installed."""
        await (connect if request.param == "connected" else provision)(store, slack)
        slack.calls.clear()
        return credentials(store)

    async def test_without_a_token_it_gets_a_new_link(self, store, slack, app):
        # A workspace that needs an admin's approval can take longer than the link or the token lasts
        links = [await provision(store, slack, configuration_token=None) for _ in range(2)]
        assert slack.calls == []
        assert [link["app_id"] for link in links] == [APP_ID] * 2 and state_of(links[0]) != state_of(links[1])
        assert credentials(store) == app
        await complete(store, slack, state_of(links[1]))
        assert credentials(store)["bot_token"] == BOT_TOKEN

    async def test_with_a_token_its_manifest_is_updated(self, store, slack, app):
        result = await provision_slack_app(
            store, INTERFACE_ID, PUBLIC_URL, "Renamed", CONFIGURATION_TOKEN, http_client=slack.http
        )
        assert slack.methods == [UPDATE] and result["app_id"] == slack.sent(UPDATE)["app_id"] == APP_ID
        assert json.loads(slack.sent(UPDATE)["manifest"]) == build_slack_manifest(PUBLIC_URL, INTERFACE_ID, "Renamed")
        # A connected bot keeps answering with its token until the new install is done
        assert credentials(store) == app

    @pytest.mark.parametrize(
        "reply",
        [
            pytest.param(httpx.Response(429, headers={"Retry-After": "30"}), id="rate limited"),
            pytest.param(refusal_of("invalid_manifest"), id="refused"),
            pytest.param(httpx.ReadTimeout("slow"), id="timed out"),
        ],
    )
    async def test_a_failed_update_changes_nothing_and_can_be_retried(self, store, slack, app, reply):
        slack.replies(UPDATE, reply)
        with refused():
            await provision(store, slack)
        assert credentials(store) == app
        assert (await provision(store, slack))["app_id"] == APP_ID
        assert slack.methods == [UPDATE, UPDATE]

    @pytest.mark.parametrize("token", [None, CONFIGURATION_TOKEN])
    async def test_an_app_connected_by_hand_is_not_replaced(self, store, slack, token):
        by_hand = store.save_credentials(INTERFACE_ID, {"bot_token": BOT_TOKEN, "signing_secret": SIGNING_SECRET})
        with refused(409):
            await provision(store, slack, configuration_token=token)
        assert slack.calls == [] and credentials(store) == by_hand


# ----------------------------------------------------------------- OAuth callback


class TestCompletingTheInstall:
    async def test_the_bot_token_is_stored_and_the_workspace_returned(self, store, slack):
        state = state_of(await provision(store, slack))
        pending = credentials(store)
        workspace = await complete(store, slack, state)
        assert workspace == {"workspace_id": "T0ACME", "workspace_name": "Acme", "bot_user_id": "U0BOT"}
        stored = credentials(store)
        assert stored["generation"] != pending["generation"]
        assert stored == {**pending, **workspace, "bot_token": BOT_TOKEN, "generation": stored["generation"]}
        assert store.load_oauth_state(INTERFACE_ID) is None

    async def test_the_code_is_exchanged_with_the_redirect_uri_it_was_issued_for(self, store, slack):
        result = await provision(store, slack)
        await complete(store, slack, state_of(result), code="the-code")
        assert slack.sent(EXCHANGE) == {
            "client_id": f"client-of-{APP_ID}",
            "client_secret": CLIENT_SECRET,
            "code": "the-code",
            "redirect_uri": CALLBACK_URL,
        }
        assert not slack.requests[-1].url.query

    async def test_an_interface_id_with_dots_completes(self, store, slack):
        result = await provision(store, slack, interface_id="support.v2.slack")
        await complete(store, slack, state_of(result))
        assert store.load_credentials("support.v2.slack")["bot_token"] == BOT_TOKEN

    @pytest.mark.parametrize(
        "forge",
        [
            pytest.param(lambda state: "", id="empty"),
            pytest.param(lambda state: "no-dot", id="no interface"),
            pytest.param(lambda state: f"{INTERFACE_ID}.", id="no nonce"),
            pytest.param(lambda state: f"{INTERFACE_ID}.{'0' * 64}", id="wrong nonce"),
            pytest.param(lambda state: state[:-1], id="cut short"),
            pytest.param(lambda state: f"sales-slack.{state.rpartition('.')[2]}", id="another interface"),
            pytest.param(lambda state: f"{INTERFACE_ID}." + "\u00e9" * 64, id="not ASCII"),
        ],
    )
    async def test_a_forged_state_is_refused_and_leaves_the_real_one_usable(self, store, slack, forge):
        state = state_of(await provision(store, slack))
        with refused(400):
            await complete(store, slack, forge(state))
        assert EXCHANGE not in slack.methods
        await complete(store, slack, state)

    async def test_a_missing_code_is_refused(self, store, slack):
        state = state_of(await provision(store, slack))
        with refused(400):
            await complete(store, slack, state, code="")
        assert EXCHANGE not in slack.methods

    async def test_an_expired_state_is_refused(self, store, slack):
        state = state_of(await provision(store, slack))
        stored = store.load_oauth_state(INTERFACE_ID)
        store.save_oauth_state(INTERFACE_ID, {**stored, "expires_at": int(time.time()) - 1})
        with refused(400):
            await complete(store, slack, state)
        assert EXCHANGE not in slack.methods

    async def test_a_replayed_callback_is_refused(self, store, slack):
        state = state_of(await provision(store, slack))
        await complete(store, slack, state)
        connected = credentials(store)
        with refused(400):
            await complete(store, slack, state)
        assert slack.methods.count(EXCHANGE) == 1 and credentials(store) == connected

    async def test_two_callbacks_at_once_exchange_one_code(self, store, slack):
        state = state_of(await provision(store, slack))
        outcomes = await asyncio.gather(*(complete(store, slack, state) for _ in range(4)), return_exceptions=True)
        assert sum(isinstance(outcome, dict) for outcome in outcomes) == 1
        assert sum(isinstance(outcome, SlackProvisioningError) for outcome in outcomes) == 3
        assert slack.methods.count(EXCHANGE) == 1

    async def test_a_newer_link_supersedes_the_older(self, store, slack):
        older = state_of(await provision(store, slack))
        newer = state_of(await provision(store, slack, configuration_token=None))
        with refused(400):
            await complete(store, slack, older)
        assert EXCHANGE not in slack.methods
        await complete(store, slack, newer)

    async def test_a_callback_after_a_disconnect_does_not_reconnect(self, store, slack):
        state = state_of(await provision(store, slack))
        store.disconnect(INTERFACE_ID)
        with refused(400):
            await complete(store, slack, state)
        assert EXCHANGE not in slack.methods and store.load_credentials(INTERFACE_ID) is None

    async def test_a_link_for_credentials_replaced_since_does_not_connect(self, store, slack):
        state = state_of(await provision(store, slack))
        by_hand = store.save_credentials(INTERFACE_ID, {"bot_token": "xoxb-by-hand", "signing_secret": "s"})
        with refused(400):
            await complete(store, slack, state)
        assert EXCHANGE not in slack.methods and credentials(store) == by_hand

    async def test_a_disconnect_during_the_exchange_wins(self, store, slack):
        state = state_of(await provision(store, slack))
        slack.during[EXCHANGE] = lambda: store.disconnect(INTERFACE_ID)
        with refused(400):
            await complete(store, slack, state)
        assert store.load_credentials(INTERFACE_ID) is None

    async def test_credentials_saved_during_the_exchange_win(self, store, slack):
        state = state_of(await provision(store, slack))
        by_hand = {"bot_token": "xoxb-by-hand", "signing_secret": "s"}
        slack.during[EXCHANGE] = lambda: store.save_credentials(INTERFACE_ID, by_hand)
        with refused(400):
            await complete(store, slack, state)
        assert credentials(store)["bot_token"] == "xoxb-by-hand"

    @pytest.mark.parametrize(
        "reply, mentions",
        [
            pytest.param(installed(is_enterprise_install=True, team=None, enterprise={"id": "E0"}), "", id="org"),
            pytest.param(installed(is_enterprise_install=True), "", id="org that names a workspace"),
            pytest.param(refusal_of("invalid_code"), "invalid_code", id="refused"),
            pytest.param(installed(access_token=None), "", id="no bot token"),
            pytest.param(installed(team=None), "", id="no workspace"),
            pytest.param(httpx.Response(502, text=" ".join(SECRETS)), "", id="bad gateway"),
            pytest.param(httpx.ConnectError("no route"), "", id="unreachable"),
        ],
    )
    @pytest.mark.parametrize("already_connected", [False, True], ids=["first install", "reinstall"])
    async def test_an_unusable_answer_changes_nothing_and_can_be_retried(
        self, store, slack, reply, mentions, already_connected
    ):
        await (connect if already_connected else provision)(store, slack)
        before = credentials(store)
        state = state_of(await provision(store, slack, configuration_token=None))
        slack.replies(EXCHANGE, reply)
        with refused(mentions=mentions):
            await complete(store, slack, state)
        assert credentials(store) == before
        await complete(store, slack, state_of(await provision(store, slack, configuration_token=None)))
        assert credentials(store)["bot_token"] == BOT_TOKEN

    async def test_a_save_the_database_dropped_is_not_reported_as_connected(self, db, store, slack, monkeypatch):
        state = state_of(await provision(store, slack))
        monkeypatch.setattr(db, "upsert_auth_token", lambda token: None)
        with pytest.raises(CredentialStoreError):
            await complete(store, slack, state)


# ----------------------------------------------------------------- pasted bot token


class TestCheckingAPastedToken:
    async def check(self, slack: SlackApi) -> Dict[str, Any]:
        result = await verify_slack_bot_token(BOT_TOKEN, http_client=slack.http)
        assert secrets_in(json.dumps(result)) == []
        return result

    async def test_it_names_the_workspace_bot_and_app(self, slack):
        assert await self.check(slack) == {
            "app_id": APP_ID,
            "workspace_id": "T0ACME",
            "workspace_name": "Acme",
            "bot_user_id": "U0BOT",
        }
        for request in slack.requests:
            assert request.headers["authorization"] == f"Bearer {BOT_TOKEN}"
            assert BOT_TOKEN not in str(request.url)

    @pytest.mark.parametrize(
        "reply", [refusal_of("missing_scope"), httpx.Response(500, text=BOT_TOKEN), httpx.ConnectError("no route")]
    )
    async def test_an_unknown_app_does_not_fail_the_check(self, slack, reply):
        slack.replies("bots.info", reply)
        result = await self.check(slack)
        assert result["workspace_id"] == "T0ACME" and result["app_id"] is None

    @pytest.mark.parametrize(
        "reply, mentions",
        [
            pytest.param(refusal_of("invalid_auth"), "invalid_auth", id="refused"),
            pytest.param(
                {"ok": True, "team_id": "T0ACME", "bot_id": "B0BOT", "is_enterprise_install": True}, "", id="org"
            ),
            pytest.param({"ok": True, "team_id": "T0ACME", "user_id": "U0ADMIN"}, "bot token", id="user token"),
            pytest.param(httpx.Response(200, text=BOT_TOKEN), "", id="not JSON"),
            pytest.param(httpx.ConnectError("no route"), "", id="unreachable"),
        ],
    )
    async def test_a_token_that_cannot_run_the_bot_is_refused(self, slack, reply, mentions):
        slack.replies("auth.test", reply)
        with refused(mentions=mentions):
            await self.check(slack)


def test_the_error_is_one_fastapi_answers_with():
    error = SlackProvisioningError(status_code=429, detail="Slack limits how often this can be done")
    assert isinstance(error, HTTPException)
    assert (error.status_code, error.detail) == (429, "Slack limits how often this can be done")
