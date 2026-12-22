"""A Slack sender as a user in the user directory: ``Slack(authorize_senders=True)``.

Real Slack message events are handled against a real AgentOS, so the user directory, the role
store and the checks are the ones a deployment runs. Only Slack's Web API is a fake.
"""

import itertools
import time
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import AsyncMock, patch

import jwt
import pytest

pytest.importorskip("slack_sdk", reason="slack_sdk not installed")

from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, OSManager
from agno.os.authz import PLATFORM, READ, RUN, Authorization, Role, UserDirectory
from agno.os.authz.run_context import restore_authorization
from agno.os.interfaces.slack import Slack, executor, security
from agno.os.interfaces.slack.handlers import handle_message
from agno.os.interfaces.slack.helpers import resolve_slack_user
from agno.run.authorization import InterfaceAuthorization

from .conftest import BOT_ID, BOT_USER_ID, make_async_client_mock, make_event_body, make_service_account

SECRET = "slack-directory-users-secret-at-least-256-bits-long"
OS_ID = "slack-directory-users-os"
WORKSPACE = "T123"
ANSWER = "the answer"


def _member(member_id: str, email: Optional[str], confirmed: bool = True, **fields: Any) -> Dict[str, Any]:
    return {
        "id": member_id,
        "team_id": WORKSPACE,
        "name": member_id.lower(),
        "is_email_confirmed": confirmed,
        "profile": {"email": email, "real_name": member_id.title()},
        **fields,
    }


ALICE = _member("U_ALICE", "alice@example.com")
BOB = _member("U_BOB", "bob@example.com")
UNCONFIRMED = _member("U_NEW", "ceo@example.com", confirmed=False)
GUEST = _member("U_GUEST", "guest@partner.com", is_restricted=True)
EXTERNAL = _member("U_EXT", "ext@other.com", team_id="T_OTHER")
GRID_MEMBER = _member("U_GRID", "grid@example.com", team_id="T_HOME", enterprise_user={"teams": [WORKSPACE]})
APP_USER = _member("U_APP", None, is_bot=True)
MEMBERS = {m["id"]: m for m in (ALICE, BOB, UNCONFIRMED, GUEST, EXTERNAL, GRID_MEMBER, APP_USER)}
# bots.info: this bot, and another app's bot that posts through a webhook
BOTS = {
    BOT_ID: {"id": BOT_ID, "app_id": "A0SELF", "name": "helper"},
    "B_HOOK": {"id": "B_HOOK", "app_id": "A_APP", "name": "hook"},
}


class _FixtureModel(Model):
    def __init__(self):
        super().__init__(id="fixture", provider="test")

    def invoke(self, *args, **kwargs):
        return ModelResponse(role="assistant", content=ANSWER, response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke()

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke()

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke()

    def parse_args(self, *args, **kwargs):
        return {}

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


def member_role() -> Role:
    return Role("member", scopes=READ + RUN)


def platform_role() -> Role:
    return Role("platform", scopes=READ + RUN + PLATFORM)


def _token(sub: str, scopes: Optional[List[str]] = None) -> Dict[str, str]:
    payload: Dict[str, Any] = {"sub": sub, "aud": OS_ID, "exp": int(time.time()) + 3600}
    if scopes is not None:
        payload["scopes"] = scopes
    return {"Authorization": "Bearer " + jwt.encode(payload, SECRET, algorithm="HS256")}


ADMIN = _token("root@example.com", ["agent_os:admin"])
_message_number = itertools.count(1)


class _System:
    """One AgentOS with an agent on Slack, or Super Agent on Slack, and Slack's Web API as a fake."""

    def __init__(
        self,
        tmp_path,
        *,
        roles: Optional[List[Role]] = None,
        authorization: bool = True,
        user_directory: Any = None,
        super_agent: bool = False,
        audit: bool = False,
        **slack: Any,
    ):
        self.db = SqliteDb(db_file=str(tmp_path / "os.db"))
        self.authz = Authorization(
            verification_keys=[SECRET], algorithm="HS256", audience=OS_ID, roles=roles, audit=audit
        )
        self.directory = user_directory if isinstance(user_directory, UserDirectory) else None
        helper = Agent(id="helper", name="Helper", model=_FixtureModel(), db=self.db)
        self.os = AgentOS(
            id=OS_ID,
            db=self.db,
            agents=[helper],
            authorization=self.authz if authorization else False,
            user_directory=user_directory,
            manager=OSManager(model=_FixtureModel()) if super_agent else None,
            telemetry=False,
        )
        settings = {"token": "xoxb-test", "signing_secret": "slack-secret", "streaming": False, **slack}
        settings.setdefault("authorize_senders", True)
        settings.setdefault("resolve_user_identity", True)
        if super_agent:
            self.interface = Slack(team=self.os.manager, **settings)
        else:
            self.interface = Slack(agent=helper, **settings)
        self.os.interfaces.append(self.interface)
        self.app = self.os.get_app()
        self.ctx = self.interface.ctx.bind(self.app)
        # The bot knows its own id, as after Slack's auth.test: without it another app's message is never read
        self.ctx.bot_user_id = BOT_USER_ID
        self.web = TestClient(self.app)
        self.users_info = AsyncMock(side_effect=self._users_info)
        self.bots_info = AsyncMock(side_effect=self._bots_info)
        self.last_event_context: Any = None

    async def _users_info(self, user: str) -> Dict[str, Any]:
        return {"ok": True, "user": MEMBERS[user]}

    async def _bots_info(self, bot: str) -> Dict[str, Any]:
        return {"ok": True, "bot": BOTS[bot]}

    async def send(self, member: Optional[Dict[str, Any]], **event_fields: Any) -> Tuple[List[str], List[str]]:
        """Handle one Slack message. Returns the answers posted and the private replies to the sender."""
        client = make_async_client_mock()
        client.users_info = self.users_info
        client.bots_info = self.bots_info
        number = next(_message_number)
        body = make_event_body(
            user=member["id"] if member else "",
            ts=f"17000{number:05d}.000100",
            event_id=f"Ev{number}",
            team_id=WORKSPACE,
            **event_fields,
        )
        with patch.object(executor, "run_event", wraps=executor.run_event) as run_event:
            await handle_message(body, client, self.ctx)
        self.last_event_context = run_event.call_args.args[0] if run_event.called else None
        answers = [call.kwargs.get("text") for call in client.chat_postMessage.call_args_list]
        private = [call.kwargs.get("text") for call in client.chat_postEphemeral.call_args_list]
        return answers, private

    def user(self, user_id: str) -> Optional[Dict[str, Any]]:
        return self.web.get(f"/users/{user_id}", headers=ADMIN).json() if self.has_user(user_id) else None

    def has_user(self, user_id: str) -> bool:
        return self.web.get(f"/users/{user_id}", headers=ADMIN).status_code == 200

    def give_role(self, user_id: str, role: str) -> None:
        """An admin gives a user a role through the API, as the UI does."""
        response = self.web.post(f"/authz/subjects/{user_id}/roles", json={"role": role}, headers=ADMIN)
        assert response.status_code == 200, response.text

    def slack_decisions(self) -> List[Tuple[str, str, str]]:
        """The Slack rows of the decision log, read through the API as the UI does."""
        rows = self.web.get("/authz/decisions", headers=ADMIN).json()["data"]
        return sorted(
            (row["action"], row["actor"], row["target"]) for row in rows if row["target"].startswith("SLACK ")
        )


RAN = ([ANSWER], [])
NO_ACCESS = ([], [security._NO_ACCESS_MESSAGE.format(name="Helper")])
NO_PLATFORM_ACCESS = ([], [security._PLATFORM_ACCESS_MESSAGE])
DISABLED = ([], [security._DISABLED_MESSAGE])
OUTSIDER = ([], [security._OUTSIDER_MESSAGE])


# ----------------------------------------------------------------- the first message creates the user


@pytest.mark.asyncio
async def test_first_message_creates_the_user_by_email_with_the_default_role(tmp_path):
    # The settings the templates use: two roles, and member as the role a new user gets
    system = _System(
        tmp_path, roles=[member_role(), platform_role()], user_directory=UserDirectory(default_role="member")
    )
    assert not system.has_user("alice@example.com")
    assert await system.send(ALICE) == RAN
    user = system.user("alice@example.com")
    assert user["email"] == "alice@example.com" and not user["disabled"]
    assert system.authz.roles_of("alice@example.com") == ["member"]
    # One person is one user: nothing is kept under the Slack member id
    assert not system.has_user("U_ALICE")


@pytest.mark.asyncio
async def test_first_message_creates_the_user_with_no_role_without_a_default(tmp_path):
    system = _System(tmp_path, roles=[member_role(), platform_role()], user_directory=True)
    assert await system.send(ALICE) == NO_ACCESS
    assert system.has_user("alice@example.com")
    assert system.authz.roles_of("alice@example.com") == []
    # An admin gives the role, and the next message runs
    system.give_role("alice@example.com", "member")
    assert await system.send(ALICE) == RAN


@pytest.mark.asyncio
async def test_the_same_person_on_the_web_and_in_slack_is_one_user(tmp_path):
    system = _System(
        tmp_path, roles=[member_role(), platform_role()], user_directory=UserDirectory(default_role="member")
    )
    # Signed in on the web first: the token's sub is the email
    assert system.web.get("/agents/helper", headers=_token("alice@example.com")).status_code == 200
    created = system.user("alice@example.com")
    assert await system.send(ALICE) == RAN
    assert system.user("alice@example.com")["created_at"] == created["created_at"]
    assert system.web.get("/users", headers=ADMIN).json()["meta"]["total_count"] == 2  # alice and the admin
    # A change made to that one user applies in both places
    system.web.patch("/users/alice@example.com", json={"disabled": True}, headers=ADMIN).raise_for_status()
    assert await system.send(ALICE) == DISABLED
    assert system.web.get("/agents/helper", headers=_token("alice@example.com")).status_code == 403


# ----------------------------------------------------------------- Super Agent needs platform access


@pytest.mark.asyncio
async def test_super_agent_refuses_a_member_and_runs_after_platform_is_given(tmp_path):
    system = _System(
        tmp_path,
        roles=[member_role(), platform_role()],
        user_directory=UserDirectory(default_role="member"),
        super_agent=True,
    )
    assert await system.send(ALICE) == NO_PLATFORM_ACCESS
    assert system.authz.roles_of("alice@example.com") == ["member"]
    system.give_role("alice@example.com", "platform")
    assert await system.send(ALICE) == RAN
    # Moved back, the next message is refused again: the role is read on every message
    system.give_role("alice@example.com", "member")
    assert await system.send(ALICE) == NO_PLATFORM_ACCESS


@pytest.mark.asyncio
async def test_super_agent_refuses_a_sender_with_no_role(tmp_path):
    system = _System(tmp_path, roles=[member_role(), platform_role()], user_directory=True, super_agent=True)
    assert await system.send(ALICE) == NO_PLATFORM_ACCESS
    assert system.authz.roles_of("alice@example.com") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("super_agent", [False, True])
async def test_disabling_the_user_stops_their_next_message(tmp_path, super_agent):
    system = _System(
        tmp_path,
        roles=[member_role(), platform_role()],
        user_directory=UserDirectory(default_role="platform"),
        super_agent=super_agent,
    )
    assert await system.send(ALICE) == RAN
    system.web.patch("/users/alice@example.com", json={"disabled": True}, headers=ADMIN).raise_for_status()
    assert await system.send(ALICE) == DISABLED
    system.web.patch("/users/alice@example.com", json={"disabled": False}, headers=ADMIN).raise_for_status()
    assert await system.send(ALICE) == RAN


@pytest.mark.asyncio
@pytest.mark.parametrize("super_agent", [False, True])
async def test_each_decision_is_written_to_the_decision_log(tmp_path, super_agent):
    system = _System(
        tmp_path,
        roles=[member_role(), platform_role()],
        user_directory=UserDirectory(default_role="platform"),
        super_agent=super_agent,
        audit=True,
    )
    assert await system.send(ALICE) == RAN
    system.web.patch("/users/alice@example.com", json={"disabled": True}, headers=ADMIN).raise_for_status()
    assert await system.send(ALICE) == DISABLED
    # One allowed and one refused row, for the run route the message stands for
    target = f"SLACK /{system.ctx.resource}/{system.ctx.entity_id}/runs"
    assert system.slack_decisions() == [
        ("access.allowed", "alice@example.com", target),
        ("access.denied", "alice@example.com", target),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("super_agent", [False, True])
@pytest.mark.parametrize("failing", ["provider", "role-store"])
async def test_a_permission_check_that_raises_refuses_the_message(tmp_path, super_agent, failing):
    system = _System(
        tmp_path,
        roles=[member_role(), platform_role()],
        super_agent=super_agent,
        default_role="platform",
        audit=True,
    )
    # The role check, or the read of the sender's roles for Slack's default role, raises
    target = system.app.state.authorization_provider if failing == "provider" else system.app.state.role_store
    method = "aauthorize_route" if failing == "provider" else "aroles_of"
    record = AsyncMock()
    with (
        patch.object(target, method, new=AsyncMock(side_effect=RuntimeError("roles down"))),
        patch.object(security, "arecord_slack_decision", new=record),
    ):
        answers, private = await system.send(ALICE)
    # A provider that raised is a denial, as over HTTP, and its error is not shown
    assert (answers, private) == ([], [security._PERMISSIONS_UNAVAILABLE_MESSAGE])
    assert record.await_args.args[1] == "alice@example.com"
    assert record.await_args.kwargs["allowed"] is False and record.await_args.kwargs["reason"] == "provider_error"


# ----------------------------------------------------------------- how the settings combine


@pytest.mark.asyncio
async def test_authorization_without_a_user_directory(tmp_path):
    # No user records are kept. A sender is refused unless Slack has a default role, which every sender then gets
    system = _System(tmp_path)
    assert await system.send(ALICE) == NO_ACCESS
    assert system.app.state.user_store is None

    system = _System(
        tmp_path / "with-default", roles=[Role("slack", scopes=["agents:helper:run"])], default_role="slack"
    )
    assert await system.send(ALICE) == RAN
    assert await system.send(BOB) == RAN
    assert system.app.state.user_store is None and system.authz.roles_of("alice@example.com") == []


@pytest.mark.asyncio
async def test_authorization_with_a_user_directory_and_no_roles_in_code(tmp_path):
    # Users are added with no role, and refused until an admin makes a role in the UI and gives it to them
    system = _System(tmp_path, user_directory=True)
    assert await system.send(ALICE) == NO_ACCESS
    assert system.has_user("alice@example.com")
    system.web.post("/authz/roles", json={"slug": "helpers", "name": "Helpers"}, headers=ADMIN).raise_for_status()
    system.web.put(
        "/authz/roles/helpers/scopes", json={"scopes": ["agents:helper:run"]}, headers=ADMIN
    ).raise_for_status()
    system.give_role("alice@example.com", "helpers")
    assert await system.send(ALICE) == RAN
    # Bob was given nothing
    assert await system.send(BOB) == NO_ACCESS


@pytest.mark.asyncio
async def test_slack_default_role_is_the_role_of_a_sender_who_holds_none(tmp_path):
    viewer = Role("viewer", scopes=["agents:read"])
    system = _System(tmp_path, roles=[member_role(), viewer], user_directory=True, default_role="member")
    # Alice holds no role, so the Slack default role decides, and she is not given it in the directory
    assert await system.send(ALICE) == RAN
    assert system.authz.roles_of("alice@example.com") == []
    # Bob holds a role of his own, so that role decides
    system.give_role("bob@example.com", "viewer")
    assert await system.send(BOB) == NO_ACCESS


@pytest.mark.asyncio
async def test_authorization_off_checks_nothing_and_lists_who_showed_up(tmp_path):
    system = _System(tmp_path, authorization=False, user_directory=True)
    assert await system.send(ALICE) == RAN
    assert system.app.state.user_store.get("alice@example.com")["email"] == "alice@example.com"


@pytest.mark.asyncio
async def test_without_authorize_senders_nothing_changes(tmp_path):
    # As on main: an agent's sender is not checked and no user is created
    system = _System(
        tmp_path,
        roles=[member_role()],
        user_directory=UserDirectory(default_role="member"),
        authorize_senders=False,
    )
    assert await system.send(ALICE) == RAN
    assert not system.has_user("alice@example.com")


# ----------------------------------------------------------------- who the sender is


@pytest.mark.asyncio
async def test_an_unconfirmed_email_is_never_the_user_id(tmp_path):
    system = _System(tmp_path, roles=[member_role()], user_directory=UserDirectory(default_role="member"))
    # An admin role waits for the address the sender typed into their Slack profile
    system.authz.set_role_scopes("admin", ["agent_os:admin"])
    system.authz.assign("ceo@example.com", "admin")
    assert await system.send(UNCONFIRMED) == RAN
    assert not system.has_user("ceo@example.com")
    user = system.user("U_NEW")
    assert user["email"] is None
    assert system.authz.roles_of("U_NEW") == ["member"]


@pytest.mark.asyncio
async def test_an_unconfirmed_email_is_not_used_without_authorize_senders_either():
    client = make_async_client_mock()
    client.users_info = AsyncMock(return_value={"ok": True, "user": UNCONFIRMED})
    assert (await resolve_slack_user(client, "U_NEW"))[0] == "U_NEW"
    client.users_info = AsyncMock(return_value={"ok": True, "user": ALICE})
    assert (await resolve_slack_user(client, "U_ALICE"))[0] == "alice@example.com"


@pytest.mark.asyncio
async def test_without_resolve_user_identity_the_user_is_the_slack_member_id(tmp_path):
    system = _System(
        tmp_path,
        roles=[member_role()],
        user_directory=UserDirectory(default_role="member"),
        resolve_user_identity=False,
    )
    assert await system.send(ALICE) == RAN
    user = system.user("U_ALICE")
    # The confirmed email labels the user; it is not their id
    assert user["email"] == "alice@example.com"
    assert not system.has_user("alice@example.com")


@pytest.mark.asyncio
@pytest.mark.parametrize("outsider", [GUEST, EXTERNAL], ids=["guest", "another-organization"])
async def test_a_guest_or_external_sender_starts_disabled_until_an_admin_enables_them(tmp_path, outsider):
    system = _System(tmp_path, roles=[member_role()], user_directory=UserDirectory(default_role="member"))
    user_id = outsider["profile"]["email"]
    assert await system.send(outsider) == OUTSIDER
    assert system.user(user_id)["disabled"] is True
    assert system.authz.roles_of(user_id) == []
    assert await system.send(outsider) == OUTSIDER
    # Enabled by an admin, they are a user like any other
    system.web.patch(f"/users/{user_id}", json={"disabled": False}, headers=ADMIN).raise_for_status()
    assert await system.send(outsider) == RAN


@pytest.mark.asyncio
async def test_a_guest_is_refused_where_no_directory_can_hold_them(tmp_path):
    system = _System(tmp_path, roles=[Role("slack", scopes=["agents:helper:run"])], default_role="slack")
    assert await system.send(ALICE) == RAN
    assert await system.send(GUEST) == OUTSIDER


@pytest.mark.asyncio
async def test_an_enterprise_grid_member_of_this_workspace_is_a_member(tmp_path):
    system = _System(tmp_path, roles=[member_role()], user_directory=UserDirectory(default_role="member"))
    assert await system.send(GRID_MEMBER) == RAN


@pytest.mark.asyncio
@pytest.mark.parametrize("app_user", [None, APP_USER], ids=["bot-id-only", "bot-user"])
async def test_another_app_is_not_run(tmp_path, app_user):
    settings: Dict[str, Any] = {"roles": [member_role()], "user_directory": UserDirectory(default_role="member")}
    # Without authorize_senders the app's message is answered, as on main
    unchecked = _System(tmp_path / "unchecked", respond_to_other_apps=True, authorize_senders=False, **settings)
    assert await unchecked.send(app_user, bot_id="B_OTHER") == RAN

    settings["user_directory"] = UserDirectory(default_role="member")
    system = _System(tmp_path / "checked", respond_to_other_apps=True, **settings)
    assert await system.send(app_user, bot_id="B_OTHER") == ([], [])
    assert system.web.get("/users", headers=ADMIN).json()["meta"]["total_count"] == 1  # the admin


@pytest.mark.asyncio
async def test_a_sender_slack_cannot_identify_is_not_run(tmp_path):
    system = _System(tmp_path, roles=[member_role()], user_directory=UserDirectory(default_role="member"))
    system.users_info.side_effect = RuntimeError("missing_scope")
    assert await system.send(ALICE) == ([], [security._SLACK_UNAVAILABLE_MESSAGE])
    assert not system.has_user("alice@example.com") and not system.has_user("U_ALICE")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refused, sender, principal, reason",
    [
        ("slack-unreachable", ALICE, "U_ALICE", "provider_error"),
        ("directory-unavailable", ALICE, "alice@example.com", "provider_error"),
        ("outsider", GUEST, "guest@partner.com", "outsider_not_enabled"),
    ],
)
async def test_a_sender_refused_before_their_role_is_read_is_recorded_with_why(
    tmp_path, refused, sender, principal, reason
):
    system = _System(tmp_path, roles=[member_role()], user_directory=UserDirectory(default_role="member"))
    if refused == "slack-unreachable":
        system.users_info.side_effect = RuntimeError("missing_scope")
    if refused == "directory-unavailable":
        system.directory.aget = AsyncMock(side_effect=RuntimeError("db down"))
    record = AsyncMock()
    with patch.object(security, "arecord_slack_decision", new=record):
        answers, _ = await system.send(sender)
    assert answers == []
    # A sender Slack cannot identify is recorded by their Slack member ID
    assert record.await_args.args[1] == principal
    assert record.await_args.kwargs == {"allowed": False, "reason": reason}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings, sender, decision",
    [
        (
            {"authorize_senders": False, "users": {"U_ALICE": "alice"}},
            BOB,
            ("access.denied", "U_BOB", "user_not_linked"),
        ),
        ({"authorize_senders": False}, ALICE, ("access.allowed", "alice@example.com", "no_scopes_required")),
        (
            {"authorize_senders": False, "super_agent": True},
            ALICE,
            ("access.allowed", "alice@example.com", "no_scopes_required"),
        ),
    ],
    ids=["not-linked", "unchecked", "super-agent-without-roles"],
)
async def test_a_message_no_role_decides_is_recorded(tmp_path, settings, sender, decision):
    system = _System(tmp_path, roles=[member_role()], audit=True, **settings)
    sink = system.app.state.authz_audit
    with patch.object(sink, "arecord", wraps=sink.arecord) as arecord:
        await system.send(sender)
    action, actor, reason = decision
    # A sender with no principal is recorded by their Slack member ID; a run no role decides is allowed
    assert system.slack_decisions() == [(action, actor, f"SLACK /{system.ctx.resource}/{system.ctx.entity_id}/runs")]
    # The scope is the HTTP route's, none for a run nothing checks; the reason reaches the sink, not the log
    required = [] if reason == "no_scopes_required" else [f"{system.ctx.resource}:run"]
    metadata = [call.args[0].metadata for call in arecord.await_args_list]
    assert [(m["required"], m.get("reason")) for m in metadata] == [(required, reason)]


@pytest.mark.asyncio
async def test_users_mapping_still_names_the_senders_it_lists(tmp_path):
    system = _System(
        tmp_path,
        roles=[member_role()],
        user_directory=UserDirectory(default_role="member"),
        users={"U_ALICE": "alice-on-the-web"},
    )
    system.authz.assign("alice-on-the-web", "member")
    assert await system.send(ALICE) == RAN
    assert not system.has_user("alice@example.com")
    # A sender the mapping leaves out is their own user
    assert await system.send(BOB) == RAN
    assert system.authz.roles_of("bob@example.com") == ["member"]


# ----------------------------------------------------------------- work that outlives the message


@pytest.mark.asyncio
async def test_authority_saved_with_a_run_reads_the_senders_role_when_it_is_used(tmp_path):
    # A Task started from the message runs later from the queue, on the authority saved with it
    system = _System(
        tmp_path,
        roles=[member_role(), platform_role()],
        user_directory=UserDirectory(default_role="platform"),
        super_agent=True,
    )
    captured: List[Any] = []
    original = security.authorize_run

    async def capture(ctx, event_context, *args, **kwargs):
        allowed = await original(ctx, event_context, *args, **kwargs)
        captured.append(event_context.authority)
        return allowed

    security.authorize_run = capture
    try:
        assert await system.send(ALICE) == RAN
    finally:
        security.authorize_run = original
    saved = captured[0].snapshot()
    assert saved["context"]["principal_id"] == "alice@example.com" and not saved["context"].get("roles")

    await restore_authorization(system.app, saved).arequire("teams", "run", "superagent")
    system.give_role("alice@example.com", "member")
    with pytest.raises(PermissionError):
        await restore_authorization(system.app, saved).arequire("teams", "run", "superagent")


# ----------------------------------------------------------------- other apps and the bot's own service account


@pytest.mark.asyncio
@pytest.mark.parametrize("super_agent", [False, True])
@pytest.mark.parametrize("authorize_senders", [True, False], ids=["authorize-senders", "without-authorize-senders"])
async def test_allowed_apps_runs_each_app_as_its_service_account(tmp_path, authorize_senders, super_agent):
    system = _System(
        tmp_path,
        roles=[member_role()],
        user_directory=UserDirectory(default_role="member"),
        super_agent=super_agent,
        authorize_senders=authorize_senders,
        respond_to_other_apps=True,
        allowed_apps={"A_APP": "reviewbot"},
    )
    make_service_account(system.app, "reviewbot", [f"{system.ctx.resource}:{system.ctx.entity_id}:run"])
    assert await system.send(APP_USER, bot_id="B_APP", app_id="A_APP") == RAN
    assert system.last_event_context.user_id == "sa:reviewbot"
    # A webhook's event names no app id, so its bot's bots.info record names the app
    assert await system.send(None, bot_id="B_HOOK", subtype="bot_message") == RAN
    # An app allowed_apps does not list is not run, and no app becomes a user in the directory
    assert await system.send(APP_USER, bot_id="B_APP", app_id="A_OTHER") == ([], [])
    assert system.web.get("/users", headers=ADMIN).json()["meta"]["total_count"] == 1  # the admin


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scopes, revoked", [(["agents:helper:run"], True), (["agents:other:run"], False)], ids=["revoked", "other-agent"]
)
async def test_an_app_whose_service_account_does_not_allow_the_run_is_not_run(tmp_path, scopes, revoked):
    system = _System(tmp_path, respond_to_other_apps=True, allowed_apps={"A_APP": "reviewbot"})
    make_service_account(system.app, "reviewbot", scopes, revoked=revoked)
    assert await system.send(APP_USER, bot_id="B_APP", app_id="A_APP") == ([], [])


@pytest.mark.asyncio
@pytest.mark.parametrize("super_agent", [False, True])
@pytest.mark.parametrize(
    "app_id, principal, reason",
    [("A_OLD", "sa:oldbot", "service_account_invalid"), ("A_ELSE", "A_ELSE", "app_not_allowed")],
    ids=["revoked-account", "unlisted-app"],
)
async def test_a_refused_app_is_recorded_with_why(tmp_path, app_id, principal, reason, super_agent):
    system = _System(
        tmp_path, super_agent=super_agent, respond_to_other_apps=True, allowed_apps={"A_OLD": "oldbot"}, audit=True
    )
    make_service_account(system.app, "oldbot", [f"{system.ctx.resource}:{system.ctx.entity_id}:run"], revoked=True)
    record = AsyncMock()
    with patch.object(security, "arecord_slack_decision", new=record):
        assert await system.send(APP_USER, bot_id="B_APP", app_id=app_id) == ([], [])
    assert record.await_args.args[1] == principal
    assert record.await_args.kwargs["allowed"] is False
    assert record.await_args.kwargs["reason"] == reason


@pytest.mark.asyncio
async def test_an_app_users_maps_runs_as_its_mapping(tmp_path):
    system = _System(
        tmp_path,
        roles=[member_role()],
        respond_to_other_apps=True,
        users={"U_APP": "alice-on-the-web"},
        allowed_apps={"A_ELSE": "reviewbot"},
    )
    system.authz.assign("alice-on-the-web", "member")
    assert await system.send(APP_USER, bot_id="B_APP", app_id="A_APP") == RAN
    assert system.last_event_context.user_id == "alice-on-the-web"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings, account, sender, decision",
    [
        (
            {"respond_to_other_apps": True, "allowed_apps": {"A_APP": "reviewbot"}},
            ("reviewbot", False),
            APP_USER,
            ("access.allowed", "sa:reviewbot", None),
        ),
        (
            {"respond_to_other_apps": True, "allowed_apps": {"A_APP": "reviewbot"}},
            ("reviewbot", True),
            APP_USER,
            ("access.denied", "sa:reviewbot", "service_account_invalid"),
        ),
        (
            {"authorize_senders": False, "service_account": "slack-bot"},
            ("slack-bot", False),
            ALICE,
            ("access.allowed", "alice@example.com", None),
        ),
        (
            {"authorize_senders": False, "service_account": "slack-bot"},
            ("slack-bot", True),
            ALICE,
            ("access.denied", "alice@example.com", "resource_access_denied"),
        ),
    ],
    ids=["app", "app-revoked", "capped", "cap-refused"],
)
async def test_an_app_or_capped_run_is_recorded(tmp_path, settings, account, sender, decision):
    system = _System(tmp_path, roles=[member_role()], audit=True, **settings)
    name, revoked = account
    make_service_account(system.app, name, ["agents:helper:run"], revoked=revoked)
    sink = system.app.state.authz_audit
    with patch.object(sink, "arecord", wraps=sink.arecord) as arecord:
        if sender == APP_USER:
            await system.send(APP_USER, bot_id="B_APP", app_id="A_APP")
        else:
            await system.send(sender)
    action, actor, reason = decision
    # An app is recorded as its service account, and a sender the bot's account refuses as themselves
    assert system.slack_decisions() == [(action, actor, f"SLACK /{system.ctx.resource}/{system.ctx.entity_id}/runs")]
    # A run the bot's own account caps is checked, so its row requires the route's scope, as an app's run does
    metadata = [call.args[0].metadata for call in arecord.await_args_list]
    assert [(m["required"], m.get("reason")) for m in metadata] == [([f"{system.ctx.resource}:run"], reason)]


@pytest.mark.asyncio
async def test_bot_service_account_caps_every_run(tmp_path):
    system = _System(
        tmp_path,
        roles=[member_role(), platform_role()],
        user_directory=UserDirectory(default_role="platform"),
        service_account="slack-bot",
    )
    make_service_account(system.app, "slack-bot", ["agents:helper:run"])
    assert await system.send(ALICE) == RAN
    authority = system.last_event_context.authority
    assert isinstance(authority, InterfaceAuthorization)
    # Alice may write Tasks, but every run through this bot is also checked against its own service account
    await authority.arequire("agents", "run", "helper")
    await authority.caller.arequire("tasks", "write")
    with pytest.raises(PermissionError):
        await authority.arequire("tasks", "write")
    # A restored run, such as a background or queued one, keeps the cap
    restored = restore_authorization(system.app, authority.snapshot())
    await restored.arequire("agents", "run", "helper")
    with pytest.raises(PermissionError):
        await restored.arequire("tasks", "write")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scopes, revoked, refusal",
    [
        (None, False, security._BOT_ACCOUNT_MESSAGE),
        (["agents:helper:run"], True, security._BOT_ACCOUNT_MESSAGE),
        (["agents:other:run"], False, security._BOT_NO_ACCESS_MESSAGE.format(name="Helper")),
    ],
    ids=["missing", "revoked", "other-agent"],
)
async def test_bot_whose_service_account_cannot_run_the_agent_refuses(tmp_path, scopes, revoked, refusal):
    system = _System(
        tmp_path,
        roles=[member_role()],
        user_directory=UserDirectory(default_role="member"),
        service_account="slack-bot",
    )
    if scopes is not None:
        make_service_account(system.app, "slack-bot", scopes, revoked=revoked)
    assert await system.send(ALICE) == ([], [refusal])


@pytest.mark.asyncio
async def test_bot_service_account_refusal_shows_under_the_message_once(tmp_path):
    system = _System(
        tmp_path,
        roles=[member_role()],
        user_directory=UserDirectory(default_role="member"),
        reply_to_mentions_only=False,
        service_account="slack-bot",
    )
    client = make_async_client_mock()
    client.users_info = system.users_info
    for i, thread_ts in enumerate([None, None, "1.0"]):
        body = make_event_body(
            user="U_ALICE", channel_type="channel", ts=f"1700000000.00010{i}", thread_ts=thread_ts, event_id=f"Ev{i}"
        )
        await handle_message(body, client, system.ctx)
    # A plain channel message is told once, under it and not in the thread it would start; a thread is told apart
    assert [call.kwargs["thread_ts"] for call in client.chat_postEphemeral.call_args_list] == [None, "1.0"]


@pytest.mark.asyncio
@pytest.mark.parametrize("account", ["created", "missing", "unknown-app"])
async def test_bot_service_account_true_uses_the_account_named_after_its_app(tmp_path, account):
    system = _System(
        tmp_path, roles=[member_role()], user_directory=UserDirectory(default_role="member"), service_account=True
    )
    system.ctx.bot_id = BOT_ID
    if account == "created":
        make_service_account(system.app, "slack-a0self", ["agents:helper:run"])
    if account == "unknown-app":
        system.bots_info.side_effect = RuntimeError("ratelimited")
    # Switched on, a bot whose account cannot be found refuses rather than run uncapped
    assert await system.send(ALICE) == (RAN if account == "created" else ([], [security._BOT_ACCOUNT_MESSAGE]))


@pytest.mark.asyncio
async def test_bot_service_account_caps_an_otherwise_unchecked_run(tmp_path):
    system = _System(tmp_path, roles=[member_role()], authorize_senders=False, service_account="slack-bot")
    make_service_account(system.app, "slack-bot", ["agents:helper:run"])
    assert await system.send(ALICE) == RAN
    event_context = system.last_event_context
    authority = event_context.authority
    # The sender is still the run's caller, so Company tools see a person; only the bot's account is checked
    assert not authority.service_account and authority.context.principal_id == event_context.user_id
    await authority.arequire("agents", "run", "helper")
    with pytest.raises(PermissionError):
        await authority.arequire("tasks", "write")
    with pytest.raises(PermissionError):
        await restore_authorization(system.app, authority.snapshot()).arequire("tasks", "write")
    # A paused run's context reused by an approval click is capped once more, never nested
    client = make_async_client_mock()
    assert await security.cap_to_bot(system.ctx, event_context, client, event_context.owner, event_context.thread_ts)
    assert isinstance(event_context.authority, InterfaceAuthorization)
    assert not isinstance(event_context.authority.caller, InterfaceAuthorization)


@pytest.mark.asyncio
async def test_bot_service_account_caps_a_users_mapped_run_as_the_mapped_user(tmp_path):
    system = _System(
        tmp_path,
        authorization=False,
        authorize_senders=False,
        users={"U_ALICE": "alice-on-the-web"},
        service_account="slack-bot",
    )
    make_service_account(system.app, "slack-bot", ["agents:helper:run"])
    assert await system.send(ALICE) == RAN
    # Without authorization only the bot's account decides, still for the user users= maps the sender to
    assert system.last_event_context.authority.context.principal_id == "alice-on-the-web"


WORKING = {
    "authorize_senders": True,
    "respond_to_other_apps": True,
    "allowed_apps": {"A_OTHER": "other-bot"},
    "service_account": True,
}


def _slack_warnings(**slack: Any) -> List[str]:
    """The warnings Slack(...) logs for its own settings."""
    helper = Agent(id="helper", name="Helper", model=_FixtureModel())
    with patch("agno.os.interfaces.slack.slack.log_warning") as warning:
        Slack(agent=helper, token="xoxb-test", signing_secret="slack-secret", **{**WORKING, **slack})
    return [call.args[0] for call in warning.call_args_list]


def _startup_warnings(tmp_path, db: Optional[str] = "sqlite", **slack: Any) -> List[str]:
    from agno.db.json import JsonDb

    helper = Agent(id="helper", name="Helper", model=_FixtureModel())
    databases = {"sqlite": lambda: SqliteDb(db_file=str(tmp_path / "os.db")), "json": lambda: JsonDb(str(tmp_path))}
    agent_os = AgentOS(
        id=OS_ID,
        db=databases[db]() if db else None,
        agents=[helper],
        interfaces=[Slack(agent=helper, token="xoxb-test", signing_secret="slack-secret", **{**WORKING, **slack})],
        telemetry=False,
    )
    with patch("agno.os.app.log_warning") as warning:
        agent_os.get_app()
    return [call.args[0] for call in warning.call_args_list if call.args[0].startswith("Slack(")]


def test_allowed_apps_without_respond_to_other_apps_warns():
    assert not _slack_warnings()
    warnings = _slack_warnings(respond_to_other_apps=False)
    assert any("Slack(allowed_apps=...) applies only with respond_to_other_apps=True" in w for w in warnings)


# No database, or one that cannot hold service accounts
@pytest.mark.parametrize("db", [None, "json"])
def test_allowed_apps_without_a_database_warns_at_startup(tmp_path, db):
    assert not _startup_warnings(tmp_path, service_account=None)
    warnings = _startup_warnings(tmp_path, db=db, service_account=None)
    assert any("so every app is refused" in w for w in warnings)
    # Apps run as their service account with or without authorize_senders
    assert any(
        "so every app is refused" in w
        for w in _startup_warnings(tmp_path, db=db, service_account=None, authorize_senders=False)
    )


@pytest.mark.parametrize("db", [None, "json"])
def test_service_account_without_a_database_warns_at_startup(tmp_path, db):
    assert not _startup_warnings(tmp_path, allowed_apps=None)
    warnings = _startup_warnings(tmp_path, db=db, allowed_apps=None)
    assert any("Slack(service_account=True)" in w and "every Slack message is refused" in w for w in warnings)
