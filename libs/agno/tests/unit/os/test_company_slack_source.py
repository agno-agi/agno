"""A Slack channel as a Goal Source: recent threads of a channel an operator approved, one document each."""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from slack_sdk.errors import SlackApiError

from agno.agent import Agent
from agno.company import AsyncCompanyManager, CompanyManager, Source, slack_source
from agno.company.config import CompanyConfig
from agno.company.declarations import AutoAccept, Routine
from agno.company.routines import _routine_failure, _RoutineAuthorization
from agno.company.slack_source import SlackAccess, bind_slack_channel, slack_access
from agno.company.sources import browse_source, read_source
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.run import RunContext
from agno.run.authorization import authorization_scope
from tests.unit.os.test_company_policy_path import SCOPES, PolicySystem, company_tools, receipts
from tests.unit.os.test_company_policy_path import chat as signed_in_chat
from tests.unit.os.test_mini_agent_tasks import headers

BOT_USER, BOT_ID = "U0BOT", "B0BOT"
VAGUE = "export is broken for me again"
SENTENCE = "the export button returns a 500 on large files"
OFFER = "I can fix the export bug. Accept?"
INTERFACES = [SimpleNamespace(type="slack", token="xoxb-test", ssl=None)]
# A second bot, in another workspace, with a #bugs of its own.
OTHER = SimpleNamespace(type="slack", token="xoxb-other", ssl=None)
# The operator approved #bugs. The bot is also a member of #random and #agentos.
ACCESS = SlackAccess(interfaces=INTERFACES, channels=["#bugs"])
SOURCE_SCOPES = [*SCOPES, "sources:write", "sources:read"]


def ts(seconds_ago, micro=100):
    return f"{int(time.time() - seconds_ago)}.{micro:06d}"


class FakeSlack:
    """The Slack Web API methods the reader calls, answering from lists a test fills in."""

    channels: list = []
    other_channels: list = [{"id": "C9BUGS", "name": "bugs", "name_normalized": "bugs"}]
    history: dict = {}
    threads: dict = {}
    refuse: dict = {}
    calls: list = []
    tokens: list = []

    def __init__(self, token=None, ssl=None):
        self.token = token
        self.retry_handlers = []

    def _answer(self, method, payload, **arguments):
        FakeSlack.calls.append((method, arguments))
        FakeSlack.tokens.append((method, self.token))
        if method in FakeSlack.refuse:
            raise SlackApiError(method, {"ok": False, **FakeSlack.refuse[method]})
        return payload

    def auth_test(self):
        identity = {"url": "https://acme.slack.com/", "team_id": "T0ACME", "user_id": BOT_USER, "bot_id": BOT_ID}
        if self.token == OTHER.token:
            identity = {"url": "https://other.slack.com/", "team_id": "T0OTHER", "user_id": "U9BOT", "bot_id": "B9BOT"}
        return self._answer("auth.test", identity)

    def users_conversations(self, **arguments):
        channels = FakeSlack.other_channels if self.token == OTHER.token else FakeSlack.channels
        return self._answer("users.conversations", {"channels": channels}, **arguments)

    def conversations_history(self, **arguments):
        messages = FakeSlack.history.get(arguments["channel"], [])
        recent = [message for message in messages if float(message["ts"]) >= float(arguments["oldest"])]
        return self._answer("conversations.history", {"messages": recent, "has_more": False}, **arguments)

    def conversations_replies(self, **arguments):
        if arguments["ts"] not in FakeSlack.threads:
            FakeSlack.calls.append(("conversations.replies", arguments))
            raise SlackApiError("conversations.replies", {"ok": False, "error": "thread_not_found"})
        return self._answer("conversations.replies", {"messages": FakeSlack.threads[arguments["ts"]]}, **arguments)

    def users_info(self, user):
        names = {"U0ALICE": "alice", "U0BOB": "bob"}
        return self._answer("users.info", {"user": {"profile": {"display_name": names.get(user)}}})


@pytest.fixture(autouse=True)
def slack(monkeypatch):
    """#bugs: Alice starts a thread and Bob gives the detail; the bot posts an offer and Alice replies under it."""
    import slack_sdk

    report, offer, old, chatter = ts(600), ts(300), ts(3 * 86400), ts(250)
    # A thread started three days ago, with a reply a minute ago.
    old_parent = {"type": "message", "user": "U0ALICE", "text": "an old report", "ts": old, "thread_ts": old}
    old_parent.update(reply_count=1, latest_reply=ts(60))
    parent = {"type": "message", "user": "U0ALICE", "text": VAGUE, "ts": report, "thread_ts": report}
    parent["reply_count"] = 2
    bot_post = {"type": "message", "bot_id": BOT_ID, "text": OFFER, "ts": offer, "thread_ts": offer, "reply_count": 1}
    FakeSlack.channels = [
        {"id": "C0BUGS", "name": "bugs", "name_normalized": "bugs"},
        {"id": "C0RANDOM", "name": "random", "name_normalized": "random"},
        {"id": "C0AGENT", "name": "agentos", "name_normalized": "agentos"},
    ]
    FakeSlack.history = {
        "C0BUGS": [
            {"type": "message", "subtype": "channel_join", "user": "U0NEW", "text": "joined", "ts": ts(100)},
            {"type": "message", "user": "U0BOB", "text": "also sent to channel", "ts": ts(200), "thread_ts": report},
            bot_post,
            parent,
            old_parent,
        ],
        "C0RANDOM": [{"type": "message", "user": "U0ALICE", "text": "the login page is down", "ts": chatter}],
        "C0AGENT": [{"type": "message", "user": "U0ALICE", "text": "the login page is down", "ts": chatter}],
    }
    FakeSlack.threads = {
        report: [
            parent,
            {
                "type": "message",
                "user": "U0BOB",
                "text": SENTENCE + " &amp; on CSV",
                "ts": ts(500),
                "thread_ts": report,
            },
            {"type": "message", "user": BOT_USER, "text": "Looking into it.", "ts": ts(400), "thread_ts": report},
        ],
        offer: [bot_post, {"type": "message", "user": "U0ALICE", "text": "yes, and fix the import too", "ts": ts(280)}],
        old: [old_parent, {"type": "message", "user": "U0BOB", "text": "it is back today", "ts": ts(60)}],
        chatter: [{"type": "message", "user": "U0ALICE", "text": "the login page is down", "ts": chatter}],
    }
    FakeSlack.refuse, FakeSlack.calls, FakeSlack.tokens = {}, [], []
    monkeypatch.setattr(slack_sdk, "WebClient", FakeSlack)
    slack_source._workspaces.clear()
    yield SimpleNamespace(report=report, offer=offer, old=old, chatter=chatter)
    slack_source._workspaces.clear()


def source(reference="#bugs", **config):
    return {"id": "source-1", "type": "slack", "reference": reference, "credential_ref": None, "config": config}


def link(thread, channel="C0BUGS"):
    return f"https://acme.slack.com/archives/{channel}/p{thread.replace('.', '')}"


# ----------------------------------------------------------------- the declaration and the approval


def test_a_slack_source_is_a_channel_name_and_a_number_of_hours():
    assert Source(type="slack", reference="#bugs").config == {}
    assert Source(type="slack", reference="#bugs", config={"lookback_hours": 48}).config == {"lookback_hours": 48}
    bound = {"channel_id": "C0BUGS", "team_id": "T0ACME"}
    assert Source(type="slack", reference="#bugs", config=bound).config == bound
    for reference in ("bugs", "C0BUGS", "#two words", "https://acme.slack.com/archives/C0BUGS"):
        with pytest.raises(ValueError, match="channel name such as #bugs"):
            Source(type="slack", reference=reference)
    for hours in (0, 169, True, "24", 1.5):
        with pytest.raises(ValueError, match="lookback_hours must be a whole number"):
            Source(type="slack", reference="#bugs", config={"lookback_hours": hours})
    with pytest.raises(ValueError, match="lookback_hours only"):
        Source(type="slack", reference="#bugs", config={"paths": ["a.md"]})
    with pytest.raises(ValueError, match="channel_id must be a Slack ID"):
        Source(type="slack", reference="#bugs", config={"channel_id": "#bugs"})
    with pytest.raises(ValueError, match="leave credential_ref out"):
        Source(type="slack", reference="#bugs", credential_ref="SLACK_TOKEN")


def test_an_operator_approves_source_channels_by_name_or_id():
    assert CompanyConfig().slack_source_channels == []
    # An empty entry, as from an environment variable that is not set, is no channel.
    assert CompanyConfig(slack_source_channels=["#bugs", " C0BUGS ", ""]).slack_source_channels == ["#bugs", "C0BUGS"]
    for wrong in (["bugs"], ["#two words"], ["https://acme.slack.com/archives/C0BUGS"]):
        with pytest.raises(ValueError, match="channel name such as #bugs or a channel ID"):
            CompanyConfig(slack_source_channels=wrong)
    for wrong in ("#bugs", [1]):
        with pytest.raises(TypeError, match="list of channel names or IDs"):
            CompanyConfig(slack_source_channels=wrong)
    # AgentOS gives the reader its interfaces, the approved channels, and the channel Super Agent reports to.
    reports = SimpleNamespace(config=SimpleNamespace(proactive=SimpleNamespace(channel="#agentos")))
    agent_os = SimpleNamespace(company=CompanyConfig(slack_source_channels=["#bugs"]), _manager=reports)
    agent_os.interfaces = INTERFACES
    access = slack_access(agent_os)
    assert (access.interfaces, list(access.channels), list(access.excluded)) == (INTERFACES, ["#bugs"], ["#agentos"])
    assert list(slack_access(SimpleNamespace(company=CompanyConfig(), _manager=None, interfaces=[])).excluded) == []


@pytest.mark.parametrize("approved", [[], ["#bugs"], ["C0BUGS"], ["#not-a-channel-the-bot-sees"]])
def test_a_channel_the_operator_did_not_approve_is_not_read(slack, approved):
    # The bot is a member of #random and can read it. That is not consent to put its text on the Company board.
    access = SlackAccess(interfaces=INTERFACES, channels=approved)
    with pytest.raises(ValueError, match="#random is not approved as a Source.*slack_source_channels in CompanyConfig"):
        browse_source(source("#random"), "run-1", slack=access)
    with pytest.raises(ValueError, match="#random is not approved as a Source"):
        browse_source(source("#random"), "run-1", path=slack.chatter, slack=access)
    with pytest.raises(ValueError, match="#random is not approved as a Source"):
        read_source(source("#random"), "run-1", links=[link(slack.chatter, "C0RANDOM")], slack=access)
    with pytest.raises(ValueError, match="#random is not approved as a Source"):
        bind_slack_channel("#random", None, access)
    assert not [method for method, _ in FakeSlack.calls if method.startswith("conversations.")]


@pytest.mark.parametrize("approved", [["#bugs"], ["C0BUGS"]])
def test_an_approved_channel_is_read_whether_approved_by_name_or_by_id(slack, approved):
    page = browse_source(source(), "run-1", slack=SlackAccess(interfaces=INTERFACES, channels=approved))
    assert [entry["path"] for entry in page["data"]] == [slack.report]


@pytest.mark.parametrize("reporting", ["#agentos", "agentos", "C0AGENT"])
def test_the_channel_super_agent_reports_to_is_never_a_source(slack, reporting):
    # The operator approved it by mistake, and the Source names it by name or is bound to its ID.
    access = SlackAccess(interfaces=INTERFACES, channels=["#bugs", "#agentos", "C0AGENT"], excluded=[reporting])
    for config in ({}, {"channel_id": "C0AGENT"}):
        with pytest.raises(ValueError, match="#agentos is the channel Super Agent posts its own reports to"):
            browse_source(source("#agentos", **config), "run-1", slack=access)
    with pytest.raises(ValueError, match="posts its own reports to"):
        bind_slack_channel("#agentos", None, access)
    assert browse_source(source(), "run-1", slack=access)["total_count"] == 1


def test_the_reports_channel_is_excluded_in_the_workspace_the_reports_go_to(slack):
    # Reports go to #bugs of the other workspace. This workspace's #bugs is another channel and is read.
    elsewhere = SlackAccess(interfaces=INTERFACES, channels=["#bugs"], excluded=["#bugs", "C9BUGS"], reporter=OTHER)
    assert browse_source(source(), "run-1", slack=elsewhere)["total_count"] == 1
    here = SlackAccess(interfaces=INTERFACES, channels=["#bugs"], excluded=["#bugs"], reporter=INTERFACES[0])
    with pytest.raises(ValueError, match="#bugs is the channel Super Agent posts its own reports to"):
        browse_source(source(), "run-1", slack=here)


def test_with_several_slack_bots_a_source_says_which_workspace_it_reads(slack):
    # Two interfaces that share one bot token are one bot.
    twice = SlackAccess(interfaces=[*INTERFACES, SimpleNamespace(type="slack", token="xoxb-test")], channels=["#bugs"])
    assert browse_source(source(), "run-1", slack=twice)["total_count"] == 1
    for interfaces in ([INTERFACES[0], OTHER], [OTHER, INTERFACES[0]]):
        FakeSlack.tokens.clear()
        both = SlackAccess(interfaces=interfaces, channels=["#bugs"])
        # No bot is picked for a Source that does not say its workspace, in whichever order they are attached.
        with pytest.raises(ValueError, match="Several Slack bots are attached.*workspace of #bugs is not known"):
            browse_source(source(), "run-1", slack=both)
        with pytest.raises(ValueError, match="Several Slack bots are attached"):
            bind_slack_channel("#bugs", None, both)
        assert not [method for method, _ in FakeSlack.tokens if method.startswith("conversations.")]
        # A Source bound to a workspace is read with that workspace's bot, and only with it.
        page = browse_source(source(team_id="T0ACME"), "run-1", slack=both)
        assert [entry["path"] for entry in page["data"]] == [slack.report]
        assert {token for method, token in FakeSlack.tokens if method.startswith("conversations.")} == {"xoxb-test"}
        assert bind_slack_channel("#bugs", {"team_id": "T0OTHER"}, both) == {
            "channel_id": "C9BUGS",
            "team_id": "T0OTHER",
        }
        with pytest.raises(ValueError, match="workspace T0GONE, and none of the Slack bots"):
            browse_source(source(team_id="T0GONE"), "run-1", slack=both)


def test_a_new_source_that_names_another_workspace_than_the_bot_is_in_is_refused(slack):
    # One bot, in T0ACME. A request for #bugs in another workspace does not get this workspace's #bugs.
    with pytest.raises(ValueError, match="#bugs in another Slack workspace than the Slack interface is in"):
        bind_slack_channel("#bugs", {"team_id": "T0OTHER"}, ACCESS)
    assert bind_slack_channel("#bugs", {"team_id": "T0ACME"}, ACCESS) == {"channel_id": "C0BUGS", "team_id": "T0ACME"}


def test_a_source_stays_bound_to_its_channel_when_names_change(slack):
    bound = bind_slack_channel("#bugs", {"lookback_hours": 48, "channel_id": "C0RANDOM"}, ACCESS)
    assert bound == {"lookback_hours": 48, "channel_id": "C0BUGS", "team_id": "T0ACME"}
    # #bugs is renamed, and another channel takes the name.
    FakeSlack.channels = [
        {"id": "C0BUGS", "name": "bugs-archive", "name_normalized": "bugs-archive"},
        {"id": "C0RANDOM", "name": "bugs", "name_normalized": "bugs"},
    ]
    slack_source._workspaces.clear()
    # Approved by name, the approval now stands for the other channel, so the bound Source reads nothing.
    with pytest.raises(ValueError, match="#bugs is not approved as a Source"):
        browse_source(source(**bound), "run-1", slack=ACCESS)
    # Approved by ID, the Source keeps reading the channel it was bound to.
    by_id = SlackAccess(interfaces=INTERFACES, channels=["C0BUGS"])
    assert [entry["link"] for entry in browse_source(source(**bound), "run-1", slack=by_id)["data"]] == [
        link(slack.report)
    ]
    # A Source bound in another workspace is not read with this one's token.
    with pytest.raises(ValueError, match="in another Slack workspace"):
        browse_source(source(**{**bound, "team_id": "T0OTHER"}), "run-1", slack=by_id)


# ----------------------------------------------------------------- reading


def test_the_index_lists_threads_people_started_in_the_window(slack):
    page = browse_source(source(), "run-1", slack=ACCESS)
    # The bot's own post, the join event, the reply sent to the channel and the old message are left out.
    # Each entry says how the thread starts and how many replies it has, so chatter is skipped without a read.
    assert page["data"] == [{"path": slack.report, "link": link(slack.report), "preview": VAGUE, "replies": 2}]
    assert page["total_count"] == 1 and page["next_offset"] is None
    # The page says a thread that is plainly chatter needs no read: each read is one of the run's tool calls.
    assert "plainly not a report needs no read" in page["note"] and "one tool call" in page["note"]
    listed = next(arguments for method, arguments in FakeSlack.calls if method == "users.conversations")
    assert listed["types"] == "public_channel,private_channel"
    history = next(arguments for method, arguments in FakeSlack.calls if method == "conversations.history")
    assert history["channel"] == "C0BUGS"
    assert 86400 - 5 < time.time() - float(history["oldest"]) < 86400 + 5
    # A longer window reaches the older message.
    wider = browse_source(source(lookback_hours=96), "run-1", slack=ACCESS)
    assert [entry["path"] for entry in wider["data"]] == [slack.report, slack.old]


def test_a_post_with_no_text_is_not_listed_so_a_scan_does_not_fail_on_it(slack):
    # An integration posts blocks with an empty text, as a deploy or alert bot does.
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": "Deploy finished"}}]
    silent = {"type": "message", "subtype": "bot_message", "bot_id": "B0DEPLOY", "text": "", "blocks": blocks}
    FakeSlack.history["C0BUGS"].insert(0, {**silent, "ts": ts(40)})
    # The same kind of post with a person's reply under it is a thread to read.
    answered = {**silent, "ts": ts(30), "thread_ts": ts(30), "reply_count": 1}
    FakeSlack.history["C0BUGS"].insert(0, answered)
    reply = {"type": "message", "user": "U0BOB", "text": "this deploy broke export", "ts": ts(20)}
    FakeSlack.threads[answered["ts"]] = [answered, {**reply, "thread_ts": answered["ts"]}]
    page = browse_source(source(), "run-1", slack=ACCESS)
    assert [entry["path"] for entry in page["data"]] == [answered["ts"], slack.report]
    assert page["data"][0]["preview"] == "" and page["data"][0]["replies"] == 1
    # Every listed path reads, so a Routine that reads each one does not end failed.
    for entry in page["data"]:
        assert browse_source(source(), "run-1", path=entry["path"], slack=ACCESS)["content"]
    assert (
        "bob: this deploy broke export"
        in browse_source(source(), "run-1", path=answered["ts"], slack=ACCESS)["content"]
    )


def test_the_index_preview_is_one_short_line(slack):
    long = {"type": "message", "user": "U0BOB", "text": "export fails\n" + "again and again " * 30, "ts": ts(45)}
    FakeSlack.history["C0BUGS"].insert(0, long)
    (first, _) = browse_source(source(), "run-1", slack=ACCESS)["data"]
    assert first["preview"].startswith("export fails again and again") and len(first["preview"]) == 160
    assert first["replies"] == 0


def test_a_reply_cannot_be_read_as_a_thread_of_its_own(slack):
    # Slack answers for a reply's timestamp with that reply. Alice replied under the bot's own post.
    reply = {"type": "message", "user": "U0ALICE", "text": "yes, and fix the import too", "ts": ts(280, 7)}
    FakeSlack.threads[reply["ts"]] = [{**reply, "thread_ts": slack.offer}]
    with pytest.raises(ValueError, match="cannot be read as evidence"):
        browse_source(source(), "run-1", path=reply["ts"], slack=ACCESS)
    with pytest.raises(ValueError, match="cannot be read as evidence"):
        read_source(source(), "run-1", links=[link(reply["ts"])], slack=ACCESS)


def test_the_window_selects_by_when_a_thread_started_not_by_its_latest_reply(slack):
    # Bob replied a minute ago to a thread Alice started three days ago.
    for _ in range(3):
        listed = browse_source(source(lookback_hours=24), "run-1", slack=ACCESS)["data"]
        assert [entry["path"] for entry in listed] == [slack.report]
        assert "it is back today" not in json.dumps(read_source(source(lookback_hours=24), "run-1", slack=ACCESS))
    # A window that reaches the start of the thread reads it with the new reply.
    (_, older) = read_source(source(lookback_hours=96), "run-1", slack=ACCESS)
    assert older["link"] == link(slack.old) and older["content"].endswith("bob: it is back today")
    # A thread started inside the window is read again on each scan, so a later reply is seen.
    FakeSlack.threads[slack.report].append({"type": "message", "user": "U0ALICE", "text": "still broken", "ts": ts(5)})
    (current,) = read_source(source(lookback_hours=24), "run-2", slack=ACCESS)
    assert current["content"].endswith("alice: still broken")


def test_a_thread_is_one_document_with_what_each_person_wrote(slack):
    read = browse_source(source(), "run-1", path=slack.report, slack=ACCESS)
    lines = read["content"].split("\n")
    assert lines[0] == "Slack thread in #bugs"
    # Alice started the thread; Bob's reply holds the detail that makes it something to fix.
    assert lines[1].endswith(f"alice: {VAGUE}") and lines[2].endswith(f"bob: {SENTENCE} & on CSV")
    assert len(lines) == 3 and "Looking into it" not in read["content"]
    assert read["link"] == link(slack.report) and read["source_id"] == "source-1" and read["run_id"] == "run-1"
    # The evidence link reads the same thread again, with the same hash.
    (again,) = read_source(source(), "run-2", links=[link(slack.report)], slack=ACCESS)
    assert again["content_hash"] == read["content_hash"] and again["link"] == read["link"]
    # A new reply changes the hash, so a proposal made from the earlier read is refused.
    FakeSlack.threads[slack.report].append({"type": "message", "user": "U0BOB", "text": "fixed?", "ts": ts(10)})
    (changed,) = read_source(source(), "run-3", links=[link(slack.report)], slack=ACCESS)
    assert changed["content_hash"] != read["content_hash"]


def test_reading_every_thread_asks_slack_for_replies_only_where_there_are_some(slack):
    documents = read_source(source(lookback_hours=96), "run-1", slack=ACCESS)
    assert [item["link"] for item in documents] == [link(slack.report), link(slack.old)]
    FakeSlack.history["C0BUGS"].append({"type": "message", "user": "U0BOB", "text": "no replies here", "ts": ts(50)})
    documents = read_source(source(lookback_hours=96), "run-1", slack=ACCESS)
    assert len(documents) == 3
    replies = [arguments["ts"] for method, arguments in FakeSlack.calls if method == "conversations.replies"]
    assert replies == [slack.report, slack.old, slack.report, slack.old]


def test_the_bots_own_post_and_the_replies_under_it_are_not_evidence(slack):
    # Alice replied under the bot's offer. Neither the offer nor her reply is listed or read.
    listed = browse_source(source(), "run-1", slack=ACCESS)["data"]
    assert slack.offer not in [entry["path"] for entry in listed]
    assert OFFER not in json.dumps(read_source(source(), "run-1", slack=ACCESS))
    assert "fix the import too" not in json.dumps(read_source(source(), "run-1", slack=ACCESS))
    with pytest.raises(ValueError, match="the bot started it"):
        read_source(source(), "run-1", links=[link(slack.offer)], slack=ACCESS)
    with pytest.raises(ValueError, match="the bot started it"):
        browse_source(source(), "run-1", path=slack.offer, slack=ACCESS)


def test_a_link_from_elsewhere_is_not_evidence(slack):
    with pytest.raises(ValueError, match="Slack thread not found"):
        read_source(source(), "run-1", links=[link("1700000000.000100")], slack=ACCESS)
    for other in ("https://example.com/page", link(slack.report) + "?thread_ts=1", "file:///etc/passwd"):
        with pytest.raises(ValueError, match="must link to threads in this Source's channel"):
            read_source(source(), "run-1", links=[other], slack=ACCESS)
    with pytest.raises(ValueError, match="path the Source index gives"):
        browse_source(source(), "run-1", path="../etc", slack=ACCESS)


def test_an_empty_scan_says_the_channel_was_read_and_a_refused_read_fails(slack):
    # Nobody started a thread in the last hour: the read worked, and says so.
    FakeSlack.history["C0BUGS"] = []
    quiet = browse_source(source(lookback_hours=1), "run-1", slack=ACCESS)
    assert quiet["data"] == [] and quiet["total_count"] == 0
    assert quiet["note"] == "#bugs was read: no thread was started in the last 1 hours."
    # An app without the history permission is an error, never an empty list.
    FakeSlack.refuse = {"conversations.history": {"error": "missing_scope", "needed": "channels:history"}}
    with pytest.raises(ValueError, match="lacks the channels:history permission.*reinstall the app") as refused:
        browse_source(source(), "run-1", slack=ACCESS)
    # A Routine run whose read was refused ends as failed, with what Slack said.
    tool = {"tool_name": "read_goal_source", "tool_call_error": True, "result": str(refused.value)}
    assert _routine_failure({"tools": [tool]}).startswith("read_goal_source failed: The Slack app lacks")
    FakeSlack.refuse = {"conversations.history": {"error": "not_in_channel"}}
    with pytest.raises(ValueError, match="The Slack bot is not in this channel"):
        browse_source(source(), "run-1", slack=ACCESS)


def test_what_a_person_is_told_when_slack_cannot_be_read():
    with pytest.raises(ValueError, match="needs a Slack interface on AgentOS"):
        browse_source(source(), "run-1", slack=SlackAccess(interfaces=[], channels=["#bugs"]))
    with pytest.raises(ValueError, match="needs a Slack interface on AgentOS"):
        browse_source(source(), "run-1")
    approved = SlackAccess(interfaces=INTERFACES, channels=["#bugs", "#private-plans"])
    with pytest.raises(ValueError, match="The Slack bot is not in #private-plans. Invite it"):
        browse_source(source("#private-plans"), "run-1", slack=approved)
    FakeSlack.refuse = {"users.conversations": {"error": "missing_scope", "needed": "groups:read"}}
    slack_source._workspaces.clear()
    with pytest.raises(ValueError, match="lacks the groups:read permission.*reinstall the app"):
        browse_source(source(), "run-1", slack=ACCESS)


def test_the_channels_and_the_bot_identity_are_looked_up_once(slack):
    for _ in range(3):
        browse_source(source(), "run-1", path=slack.report, slack=ACCESS)
    methods = [method for method, _ in FakeSlack.calls]
    assert methods.count("auth.test") == 1 and methods.count("users.conversations") == 1
    assert methods.count("conversations.replies") == 3


# ----------------------------------------------------------------- through the managers


def routine_context():
    context = RunContext(run_id="chat-run", session_id="chat-session", user_id="alice")
    context.authorization = _RoutineAuthorization(None, routine_id="routine", goal_id=None)
    return context


def managers(tmp_path, use_async, access=ACCESS):
    if use_async:
        db = AsyncSqliteDb(db_file=str(tmp_path / "company.db"))
        manager = AsyncCompanyManager(db, slack=access)
    else:
        db = SqliteDb(db_file=str(tmp_path / "company.db"))
        manager = CompanyManager(db, slack=access)

    async def call(method, **arguments):
        result = getattr(manager, method)(**arguments)
        return await result if use_async else result

    return db, call


@pytest.mark.parametrize("use_async", [False, True])
def test_an_agent_adding_a_channel_the_goal_declares_gets_the_declared_source(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        # A Source declared in code is stored by name, with no channel ID.
        declared = {**source(), "id": "declared", "goal_id": goal["id"], "user_id": None}
        stored = {**declared, "created_at": int(time.time()), "updated_at": None, "deleted_at": None}
        await db.create_source(stored) if use_async else db.create_source(stored)
        asked = dict(goal_id=goal["id"], type="slack", reference="#bugs", executor_type="team", run_id="run-1")
        row = await call("add_source", executor_id="superagent", **asked)
        assert row["id"] == "declared" and row["config"] == {}
        # Other settings for the same channel are still a conflict.
        with pytest.raises(ValueError, match="already uses this reference with conflicting configuration"):
            await call("add_source", executor_id="superagent", config={"lookback_hours": 48}, **asked)
        rows = await db.get_sources(goal_id=goal["id"]) if use_async else db.get_sources(goal_id=goal["id"])
        assert rows[1] == 1

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_one_thread_is_one_backlog_task_however_often_it_is_scanned(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def scan(run_id, key):
        index = await call("browse_source", source_id=saved["id"], run_id=run_id)
        thread = await call("browse_source", source_id=saved["id"], run_id=run_id, path=index["data"][0]["path"])
        proposal = {
            "title": "Fix the 500 on large exports",
            "brief": "Alice reports the export is broken; Bob adds that " + SENTENCE + ".",
            "proposal_key": key,
            "evidence_links": [thread["link"]],
            "evidence_hashes": {thread["link"]: thread["content_hash"]},
        }
        return await call("intake", source_id=saved["id"], run_id=run_id, proposal=proposal)

    async def run():
        nonlocal saved
        goal = await call("create", name="Product quality")
        saved = await call("create_source", goal_id=goal["id"], type="slack", reference="#bugs")
        # The Source is bound to the workspace and channel the name stands for when it is added.
        assert saved["config"] == {"channel_id": "C0BUGS", "team_id": "T0ACME"}
        task = await scan("run-1", "export-500")
        assert task["status"] == "backlog"
        assert [item["link"] for item in task["evidence"]] == [link(slack.report)]
        # The next scan gives the proposal another key, and a third comes after a new reply.
        assert (await scan("run-2", "large-file-export-error"))["id"] == task["id"]
        FakeSlack.threads[slack.report].append({"type": "message", "user": "U0BOB", "text": "any news?", "ts": ts(5)})
        assert (await scan("run-3", "a third key"))["id"] == task["id"]
        tasks, total = await call("list_tasks", goal_id=goal["id"])
        assert total == 1 and tasks[0]["id"] == task["id"]

    saved = None
    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_an_unapproved_channel_creates_no_source_and_no_task(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        with pytest.raises(ValueError, match="#random is not approved as a Source"):
            await call("create_source", goal_id=goal["id"], type="slack", reference="#random")
        assert (await call("list_sources", goal_id=goal["id"]))[1] == 0
        # A Source row for #random that is there all the same, as from a declaration in code, reads nothing.
        row = {**source("#random"), "id": "declared", "goal_id": goal["id"], "user_id": None}
        row = {**row, "created_at": int(time.time()), "updated_at": None, "deleted_at": None}
        created = db.create_source(row)
        if use_async:
            await created
        thread = link(slack.chatter, "C0RANDOM")
        proposal = {
            "title": "Fix the login page",
            "brief": "Alice reports the login page is down.",
            "proposal_key": "login",
            "evidence_links": [thread],
            "evidence_hashes": {thread: "0" * 64},
        }
        with pytest.raises(ValueError, match="#random is not approved as a Source"):
            await call("browse_source", source_id="declared", run_id="run-1")
        with pytest.raises(ValueError, match="#random is not approved as a Source"):
            await call("intake", source_id="declared", run_id="run-1", proposal=proposal)
        assert (await call("list_tasks", goal_id=goal["id"]))[1] == 0

    asyncio.run(run())


# ----------------------------------------------------------------- from chat and over HTTP


@pytest.fixture
def policy(tmp_path):
    """A deployment with a Slack interface, where the operator approved #bugs."""
    value = PolicySystem(tmp_path)
    value.os.interfaces.extend(INTERFACES)
    value.os.company.slack_source_channels.append("#bugs")
    value.manager.slack = slack_access(value.os)
    yield value
    value.db.close()


def chat():
    return signed_in_chat(scopes=SOURCE_SCOPES)


@pytest.mark.parametrize("use_async", [False, True])
def test_adding_in_chat_a_channel_the_goal_declares_in_code_returns_that_source(policy, use_async):
    goal = policy.manager.create(name="Product quality", user_id="alice")
    # A Source declared in code is stored by name, with no channel ID.
    declared = {**source(lookback_hours=48), "id": "declared", "goal_id": goal["id"], "user_id": None}
    policy.db.create_source({**declared, "created_at": int(time.time()), "updated_at": None, "deleted_at": None})
    tools = company_tools(policy)

    def add(**arguments):
        arguments = {"_agno_agent": Agent(id="superagent"), "_agno_run_context": chat(), **arguments}
        if use_async:
            return asyncio.run(tools.aadd_goal_source(goal["id"], "#bugs", **arguments))
        return tools.add_goal_source(goal["id"], "#bugs", **arguments)

    row = json.loads(add(config={"lookback_hours": 48}))
    assert row["id"] == "declared" and row["reads"].startswith("Only threads started in #bugs in the last 48 hours")
    assert policy.db.get_sources(goal_id=goal["id"])[1] == 1
    # Other settings for the same channel are still a conflict, and nothing is added.
    with pytest.raises(ValueError, match="already uses this reference with conflicting configuration"):
        add()
    assert policy.db.get_sources(goal_id=goal["id"])[1] == 1


@pytest.mark.parametrize("use_async", [False, True])
def test_super_agent_adds_an_approved_channel_by_name_for_a_person_in_chat(policy, use_async):
    goal = policy.manager.create(name="Product quality", user_id="alice")
    tools = company_tools(policy)
    agent = Agent(id="superagent")

    def add(reference, context=None, **arguments):
        arguments = {"_agno_agent": agent, "_agno_run_context": context or chat(), **arguments}
        if use_async:
            return asyncio.run(tools.aadd_goal_source(goal["id"], reference, **arguments))
        return tools.add_goal_source(goal["id"], reference, **arguments)

    row = json.loads(add("#bugs", config={"lookback_hours": 48}))
    assert (row["type"], row["reference"]) == ("slack", "#bugs")
    stored = {key: value for key, value in row["config"].items() if key != "metadata"}
    assert stored == {"lookback_hours": 48, "channel_id": "C0BUGS", "team_id": "T0ACME"}
    # The setup reply says what a read covers: threads by when they started, not by their latest reply.
    assert row["reads"] == (
        "Only threads started in #bugs in the last 48 hours, each with the replies it has when it is read. "
        "A new reply to a thread started earlier is not seen."
    )
    assert "wait for a person to accept them" in row["note"]
    listing = tools.alist_goal_sources(goal["id"]) if use_async else None
    listed = json.loads(asyncio.run(listing) if use_async else tools.list_goal_sources(goal["id"]))["data"]
    assert [item["reads"] for item in listed] == [row["reads"]]
    # The same request again, with the type named, returns the Source that exists.
    assert json.loads(add("#bugs", type="slack", config={"lookback_hours": 48}))["id"] == row["id"]
    # A channel the bot can read and the operator did not approve is refused before anything is saved.
    with pytest.raises(ValueError, match="#random is not approved as a Source"):
        add("#random")
    with pytest.raises(ValueError, match="#random is not approved as a Source"):
        add("#random", type="slack")
    # A run with no person present cannot open a channel to itself.
    with pytest.raises(PermissionError, match="Only a calling human may add a Slack channel Source"):
        add("#bugs", routine_context())
    assert policy.db.get_sources(goal_id=goal["id"])[1] == 1
    # A page is still a website Source, and a channel name is never taken for one.
    assert json.loads(add("https://docs.agno.com"))["type"] == "website"
    with pytest.raises(ValueError):
        add("#bugs", type="website")


def test_the_source_tool_offers_the_same_type_argument_in_both_variants(policy):
    tools = company_tools(policy)
    for functions in (tools.functions, tools.get_async_functions()):
        function = functions["add_goal_source"]
        function.process_entrypoint()
        assert {"goal_id", "reference", "config", "type"} == set(function.parameters["properties"])


def stored_policy(policy, routine_id):
    payload = policy.stored(routine_id)
    return payload["metadata"]["auto_accept"], payload.get("_agno_company_acceptance")


def test_a_slack_monitor_created_in_chat_only_proposes(policy, slack):
    tools = company_tools(policy)
    agent = Agent(id="superagent")
    routine = Routine(name="watch bugs", instructions="Read the channel and propose fixes.")
    # The Goal, its channel and its Routine in one request, with nobody asking for auto-accept off.
    created = json.loads(
        asyncio.run(
            tools.acreate_company_goal(
                "Product quality",
                sources=[Source(type="slack", reference="#bugs")],
                routines=[routine],
                _agno_agent=agent,
                _agno_run_context=chat(),
            )
        )
    )
    assert created["routines_auto_accept"]["watch bugs"].startswith(
        "Auto-accept is off: this Goal reads a Slack channel"
    )
    assert created["sources"][0]["reads"].startswith("Only threads started in #bugs in the last 24 hours")
    (first,) = created["metadata"]["routine_ids"]
    assert stored_policy(policy, first) == (False, None)
    (saved,) = policy.db.get_sources(goal_id=created["id"])[0]
    assert (saved["type"], saved["config"]["channel_id"]) == ("slack", "C0BUGS")
    # A Routine added later to the Goal that reads the channel.
    later = json.loads(
        asyncio.run(
            tools.acreate_goal_routine(
                created["id"], "watch bugs hourly", instructions="Read and propose.", _agno_run_context=chat()
            )
        )
    )
    assert later["auto_accept"].startswith("Auto-accept is off: this Goal reads a Slack channel")
    assert stored_policy(policy, later["id"]) == (False, None)
    # The synchronous tools say the same.
    sync = json.loads(
        tools.create_goal_routine(created["id"], "watch bugs daily", instructions="Read.", _agno_run_context=chat())
    )
    assert sync["auto_accept"].startswith("Auto-accept is off: this Goal reads a Slack channel")
    assert stored_policy(policy, sync["id"]) == (False, None)
    # A Goal with no Slack channel keeps the default: its Routine accepts its own proposals.
    other = policy.manager.create(name="Docs", user_id="alice")
    plain = json.loads(
        asyncio.run(tools.acreate_goal_routine(other["id"], "intake", instructions="Read.", _agno_run_context=chat()))
    )
    assert plain["auto_accept"].startswith("Auto-accept is on")
    assert stored_policy(policy, plain["id"])[0] == AutoAccept().model_dump()


def test_the_source_api_binds_an_approved_channel_and_refuses_any_other(policy):
    goal = policy.manager.create(name="Product quality", user_id="alice")
    body = {"goal_id": goal["id"], "type": "slack", "reference": "#random"}
    refused = policy.client.post("/company/sources", json=body, headers=headers(SOURCE_SCOPES))
    assert refused.status_code >= 400 and "not approved as a Source" in refused.text, refused.text
    assert policy.db.get_sources(goal_id=goal["id"])[1] == 0
    # A channel ID sent with the request does not choose the channel: the name does.
    body = {"goal_id": goal["id"], "type": "slack", "reference": "#bugs", "config": {"channel_id": "C0RANDOM"}}
    created = policy.client.post("/company/sources", json=body, headers=headers(SOURCE_SCOPES))
    assert created.status_code == 201, created.text
    assert created.json()["config"] == {"channel_id": "C0BUGS", "team_id": "T0ACME"}


def reports_on(agent_os, monkeypatch, channel="#agentos"):
    """Turn Super Agent's reports on as a template does: the setting with its defaults, the channel in the environment."""
    from agno.os.manager import config as manager_config

    setting = getattr(manager_config, "Proactive", None)
    # Until the reports setting is on this branch, a stand-in with the same field: no channel of its own.
    agent_os._manager.config.proactive = setting() if setting is not None else SimpleNamespace(channel=None)
    monkeypatch.setenv("AGENTOS_PROACTIVE_CHANNEL", channel)


@pytest.mark.parametrize("resolved", [False, True])
def test_the_reports_channel_named_only_in_the_environment_gives_no_task_and_no_history_read(
    policy, slack, monkeypatch, resolved
):
    # The operator put #agentos on the approved list by mistake, and a person posted a report there.
    policy.os.company.slack_source_channels.append("#agentos")
    reports_on(policy.os, monkeypatch)
    if resolved:
        # What the reports resolved at startup: their interface and the channel's ID. The channel is then renamed.
        policy.os._proactive_destination = SimpleNamespace(
            channel="#agentos", channel_id="C0AGENT", interface=INTERFACES[0], problem=None
        )
        FakeSlack.channels[2] = {"id": "C0AGENT", "name": "agent-reports", "name_normalized": "agent-reports"}
        policy.os.company.slack_source_channels.append("#agent-reports")
        monkeypatch.setenv("AGENTOS_PROACTIVE_CHANNEL", "#agent-reports-old-name")
    name = "#agent-reports" if resolved else "#agentos"
    goal = policy.manager.create(name="Product quality", user_id="alice")
    refusal = f"{name} is the channel Super Agent posts its own reports to"
    # Adding it is refused in chat and through the API.
    with pytest.raises(ValueError, match=refusal):
        company_tools(policy).add_goal_source(
            goal["id"], name, _agno_agent=Agent(id="superagent"), _agno_run_context=chat()
        )
    body = {"goal_id": goal["id"], "type": "slack", "reference": name}
    refused = policy.client.post("/company/sources", json=body, headers=headers(SOURCE_SCOPES))
    assert refused.status_code == 422 and refusal in refused.text, refused.text
    # A Source row that is there all the same, as from a declaration in code, lists and reads nothing.
    row = {**source(name), "id": "declared", "goal_id": goal["id"], "user_id": None}
    policy.db.create_source({**row, "created_at": int(time.time()), "updated_at": None, "deleted_at": None})
    manager = CompanyManager(policy.db, slack=slack_access(policy.os))
    thread = link(slack.chatter, "C0AGENT")
    proposal = {
        "title": "Fix the login page",
        "brief": "Alice reports the login page is down.",
        "proposal_key": "login",
        "evidence_links": [thread],
        "evidence_hashes": {thread: "0" * 64},
    }
    with pytest.raises(ValueError, match=refusal):
        manager.browse_source("declared", "run-1")
    with pytest.raises(ValueError, match=refusal):
        manager.browse_source("declared", "run-1", path=slack.chatter)
    with pytest.raises(ValueError, match=refusal):
        manager.intake(source_id="declared", run_id="run-1", proposal=proposal)
    assert policy.db.get_tasks(goal_id=goal["id"])[1] == 0
    assert not [method for method, _ in FakeSlack.calls if method.startswith("conversations.")]
    # With the reports off, the same channel is an approved channel like any other.
    policy.os._manager.config.proactive = None
    assert (
        CompanyManager(policy.db, slack=slack_access(policy.os)).browse_source("declared", "run-1")["total_count"] == 1
    )


# ----------------------------------------------------------------- auto-accept at acceptance


def slack_proposal(policy, goal_id, routine_id, slack, saved=None):
    """What a Routine run leaves after reading #bugs: a proposed Project and a Task with the thread as evidence."""
    saved = saved or policy.manager.create_source(goal_id=goal_id, type="slack", reference="#bugs")
    thread = policy.manager.browse_source(saved["id"], "run-1", path=slack.report)
    authority = _RoutineAuthorization(None, routine_id=routine_id, goal_id=goal_id)
    with authorization_scope(lambda: authority):
        project = policy.manager.create_project(goal_id=goal_id, name="Fixes")
    task = policy.manager.intake(
        source_id=saved["id"],
        run_id="run-1",
        routine_id=routine_id,
        project_id=project["id"],
        proposal={
            "title": "Fix the 500 on large exports",
            "brief": "Bob reports that " + SENTENCE + ".",
            "proposal_key": slack.report,
            "evidence_links": [thread["link"]],
            "evidence_hashes": {thread["link"]: thread["content_hash"]},
        },
    )
    return saved, task


def test_a_proposal_from_a_slack_channel_waits_for_a_person_under_the_default_policy(policy, slack):
    # A Routine made through the API before the channel was added has the default policy.
    goal_id = policy.manager.create(name="Docs", user_id="alice")["id"]
    routine_id = policy.api_routine(goal_id).json()["id"]
    assert policy.stored(routine_id)["metadata"]["auto_accept"] == AutoAccept().model_dump()
    _, task = slack_proposal(policy, goal_id, routine_id, slack)
    outcome = policy.outcome(policy.tick(), task["id"])
    assert outcome["status"] == "skipped"
    assert outcome["reason"].startswith("A proposal from a Slack channel waits for a person to accept it")
    record = policy.db.get_task(task["id"])
    assert record["status"] == "backlog" and not receipts(record)


def test_a_policy_that_names_the_slack_source_accepts_its_proposals(policy, slack):
    goal_id = policy.manager.create(name="Docs", user_id="alice")["id"]
    saved = policy.manager.create_source(goal_id=goal_id, type="slack", reference="#bugs")
    created = policy.api_routine(goal_id, policy={"source_ids": [saved["id"]]})
    assert created.status_code == 201, created.text
    _, task = slack_proposal(policy, goal_id, created.json()["id"], slack, saved)
    FakeSlack.calls.clear()
    outcome = policy.outcome(policy.tick(), task["id"])
    record = policy.db.get_task(task["id"])
    assert record["status"] != "backlog" and receipts(record), outcome
    # The acceptance read the thread again through the Slack interface on AgentOS.
    assert ("conversations.replies", {"channel": "C0BUGS", "ts": slack.report, "limit": 200}) in FakeSlack.calls


def test_archiving_the_slack_source_does_not_release_its_proposals(policy, slack):
    goal_id = policy.manager.create(name="Docs", user_id="alice")["id"]
    routine_id = policy.api_routine(goal_id).json()["id"]
    saved, task = slack_proposal(policy, goal_id, routine_id, slack)
    assert policy.outcome(policy.tick(), task["id"])["status"] == "skipped"
    # Someone removes the noisy Source while its proposal waits in Backlog.
    assert policy.manager.delete_source(saved["id"])
    outcome = policy.outcome(policy.tick(), task["id"])
    assert outcome["status"] == "skipped"
    assert outcome["reason"].startswith("A proposal from a Slack channel waits for a person to accept it")
    record = policy.db.get_task(task["id"])
    assert record["status"] == "backlog" and not receipts(record)


def test_a_channel_whose_approval_is_withdrawn_stops_acceptance(policy, slack):
    goal_id = policy.manager.create(name="Docs", user_id="alice")["id"]
    saved = policy.manager.create_source(goal_id=goal_id, type="slack", reference="#bugs")
    created = policy.api_routine(goal_id, policy={"source_ids": [saved["id"]]})
    _, task = slack_proposal(policy, goal_id, created.json()["id"], slack, saved)
    # The operator takes #bugs off the list. The Task that was proposed is not accepted by a policy.
    policy.os.company.slack_source_channels.clear()
    policy.outcome(policy.tick(), task["id"])
    record = policy.db.get_task(task["id"])
    assert record["status"] == "backlog" and not receipts(record)
