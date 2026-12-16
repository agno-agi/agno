"""A Slack channel as a Goal Source: the threads started lately in a channel the bot is in, one document each."""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from slack_sdk.errors import SlackApiError

from agno.agent import Agent
from agno.company import AsyncCompanyManager, CompanyManager, Goal, Source, slack_source
from agno.company.bootstrap import arehydrate_goal
from agno.company.config import CompanyConfig
from agno.company.declarations import AutoAccept, Routine
from agno.company.routines import _routine_failure, _RoutineAuthorization
from agno.company.slack_source import SlackAccess, bind_slack_channel, slack_access
from agno.company.sources import browse_source, read_source
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS, OSManager
from agno.os.interfaces.slack.context import EventContext
from agno.os.interfaces.slack.executor import _run_kwargs
from agno.os.manager import proactive
from agno.os.manager.config import Proactive
from agno.run import RunContext
from agno.run.authorization import authorization_scope
from tests.unit.os.test_company_policy_path import SCOPES, PolicySystem, company_tools, receipts
from tests.unit.os.test_company_policy_path import chat as signed_in_chat
from tests.unit.os.test_mini_agent_tasks import ScriptedModel, headers

BOT_USER, BOT_ID = "U0BOT", "B0BOT"
VAGUE = "export is broken for me again"
SENTENCE = "the export button returns a 500 on large files"
OFFER = "I can fix the export bug. Accept?"
INTERFACES = [SimpleNamespace(type="slack", token="xoxb-test", ssl=None)]
# A second bot, in another workspace, with a #bugs of its own.
OTHER = SimpleNamespace(type="slack", token="xoxb-other", ssl=None)
# The bot is a member of #bugs, #random and #agentos, and of no other channel.
ACCESS = SlackAccess(interfaces=INTERFACES)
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


def nothing_to_read(path):
    return {"path": path, "note": "This thread has nothing a person wrote. Propose nothing from it."}


def link(thread, channel="C0BUGS"):
    return f"https://acme.slack.com/archives/{channel}/p{thread.replace('.', '')}"


# ----------------------------------------------------------------- the declaration and the channel


def test_a_slack_source_is_a_channel_name_and_a_number_of_hours():
    assert Source(type="slack", reference="#bugs").config == {}
    assert Source(type="slack", reference="#bugs", config={"lookback_hours": 48}).config == {"lookback_hours": 48}
    bound = {"channel_id": "C0BUGS", "team_id": "T0ACME"}
    assert Source(type="slack", reference="#bugs", config=bound).config == bound
    # A channel is also given by its ID, as a Slack conversation knows the channel it is in.
    assert Source(type="slack", reference="C0BUGS").reference == "C0BUGS"
    for reference in ("bugs", "D0DIRECT", "#two words", "https://acme.slack.com/archives/C0BUGS"):
        with pytest.raises(ValueError, match="channel name such as #bugs, or a channel ID"):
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


def test_the_channel_is_declared_on_the_source_and_company_config_has_no_channel_setting():
    assert Source(type="slack", reference="#bugs").reference == "#bugs"
    assert not hasattr(CompanyConfig(), "slack_source_channels")
    with pytest.raises(TypeError):
        CompanyConfig(slack_source_channels=["#bugs"])
    # AgentOS gives the reader its interfaces and the channel Super Agent reports to.
    reports = SimpleNamespace(config=SimpleNamespace(proactive=SimpleNamespace(channel="#agentos")))
    agent_os = SimpleNamespace(company=CompanyConfig(), _manager=reports, interfaces=INTERFACES)
    access = slack_access(agent_os)
    assert (access.interfaces, list(access.excluded)) == (INTERFACES, ["#agentos"])
    assert list(slack_access(SimpleNamespace(company=CompanyConfig(), _manager=None, interfaces=[])).excluded) == []


@pytest.mark.parametrize("reference", ["#bugs", "#random", "C0RANDOM"])
def test_a_channel_the_bot_is_a_member_of_is_read_by_name_or_by_id(slack, reference):
    page = browse_source(source(reference), "run-1", slack=ACCESS)
    assert page["total_count"] == 1
    name, bound = bind_slack_channel(reference, None, ACCESS)
    channel_id = "C0BUGS" if reference == "#bugs" else "C0RANDOM"
    # A new Source is stored under the channel's name, bound to its ID and workspace.
    assert (name, bound) == (
        "#bugs" if reference == "#bugs" else "#random",
        {"channel_id": channel_id, "team_id": "T0ACME"},
    )


def test_a_channel_the_bot_has_not_joined_is_refused_with_the_next_step(slack):
    # Asked for by a person: what to do, and to ask again.
    with pytest.raises(ValueError, match="^Invite me to #secret, then ask me again.$"):
        bind_slack_channel("#secret", None, ACCESS)
    with pytest.raises(ValueError, match="^Invite me to that channel, then ask me again.$"):
        bind_slack_channel("C0SECRET", None, ACCESS)
    # Read by a Routine, as for a Source declared in code or a bot that was removed from the channel.
    for reference in ("#secret", "C0SECRET"):
        with pytest.raises(ValueError, match="The Slack bot is not in .*Invite it to the channel"):
            browse_source(source(reference), "run-1", slack=ACCESS)
        with pytest.raises(ValueError, match="The Slack bot is not in .*Invite it to the channel"):
            browse_source(source(reference), "run-1", path=slack.chatter, slack=ACCESS)
    assert not [method for method, _ in FakeSlack.calls if method.startswith("conversations.")]
    # Once the bot is invited, the same request works without a restart.
    FakeSlack.channels.append({"id": "C0SECRET", "name": "secret", "name_normalized": "secret"})
    assert bind_slack_channel("#secret", None, ACCESS)[1]["channel_id"] == "C0SECRET"


@pytest.mark.parametrize("reporting", ["#agentos", "agentos", "C0AGENT"])
def test_the_channel_super_agent_reports_to_is_never_a_source(slack, reporting):
    # The bot is a member of it, and the Source names it by name, by ID, or is bound to its ID.
    access = SlackAccess(interfaces=INTERFACES, excluded=[reporting])
    for config in ({}, {"channel_id": "C0AGENT"}):
        with pytest.raises(ValueError, match="#agentos is the channel Super Agent posts its own reports to"):
            browse_source(source("#agentos", **config), "run-1", slack=access)
    # A channel given by its ID is named in the refusal.
    with pytest.raises(ValueError, match="#agentos is the channel Super Agent posts its own reports to"):
        browse_source(source("C0AGENT"), "run-1", slack=access)
    for reference in ("#agentos", "C0AGENT"):
        with pytest.raises(ValueError, match="posts its own reports to"):
            bind_slack_channel(reference, None, access)
    assert browse_source(source(), "run-1", slack=access)["total_count"] == 1


def test_the_reports_channel_is_excluded_in_the_workspace_the_reports_go_to(slack):
    # Reports go to #bugs of the other workspace. This workspace's #bugs is another channel and is read.
    elsewhere = SlackAccess(interfaces=INTERFACES, excluded=["#bugs", "C9BUGS"], reporter=OTHER)
    assert browse_source(source(), "run-1", slack=elsewhere)["total_count"] == 1
    here = SlackAccess(interfaces=INTERFACES, excluded=["#bugs"], reporter=INTERFACES[0])
    with pytest.raises(ValueError, match="#bugs is the channel Super Agent posts its own reports to"):
        browse_source(source(), "run-1", slack=here)


def test_with_several_slack_bots_a_source_says_which_workspace_it_reads(slack):
    # Two interfaces that share one bot token are one bot.
    twice = SlackAccess(interfaces=[*INTERFACES, SimpleNamespace(type="slack", token="xoxb-test")])
    assert browse_source(source(), "run-1", slack=twice)["total_count"] == 1
    for interfaces in ([INTERFACES[0], OTHER], [OTHER, INTERFACES[0]]):
        FakeSlack.tokens.clear()
        both = SlackAccess(interfaces=interfaces)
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
        bound = {"channel_id": "C9BUGS", "team_id": "T0OTHER"}
        assert bind_slack_channel("#bugs", {"team_id": "T0OTHER"}, both) == ("#bugs", bound)
        with pytest.raises(ValueError, match="workspace T0GONE, and none of the Slack bots"):
            browse_source(source(team_id="T0GONE"), "run-1", slack=both)


def test_a_new_source_that_names_another_workspace_than_the_bot_is_in_is_refused(slack):
    # One bot, in T0ACME. A request for #bugs in another workspace does not get this workspace's #bugs.
    with pytest.raises(ValueError, match="#bugs in another Slack workspace than the Slack interface is in"):
        bind_slack_channel("#bugs", {"team_id": "T0OTHER"}, ACCESS)
    bound = {"channel_id": "C0BUGS", "team_id": "T0ACME"}
    assert bind_slack_channel("#bugs", {"team_id": "T0ACME"}, ACCESS) == ("#bugs", bound)


def test_a_source_stays_bound_to_its_channel_when_names_change(slack):
    # A channel ID sent with the request does not choose the channel: the name does.
    _, bound = bind_slack_channel("#bugs", {"lookback_hours": 48, "channel_id": "C0RANDOM"}, ACCESS)
    assert bound == {"lookback_hours": 48, "channel_id": "C0BUGS", "team_id": "T0ACME"}
    # #bugs is renamed, and another channel takes the name.
    FakeSlack.channels = [
        {"id": "C0BUGS", "name": "bugs-archive", "name_normalized": "bugs-archive"},
        {"id": "C0RANDOM", "name": "bugs", "name_normalized": "bugs"},
    ]
    slack_source._workspaces.clear()
    # The bound Source keeps reading the channel it was bound to, not the one that has its name now.
    assert [entry["link"] for entry in browse_source(source(**bound), "run-1", slack=ACCESS)["data"]] == [
        link(slack.report)
    ]
    # A Source bound in another workspace is not read with this one's token.
    with pytest.raises(ValueError, match="in another Slack workspace"):
        browse_source(source(**{**bound, "team_id": "T0OTHER"}), "run-1", slack=ACCESS)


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


HEADLINE = "New issue in agno-agi/agno"
SYMPTOM = 'SQLite memory search returns nothing for "Zürich" and other non-ASCII text.'
ISSUE = "https://github.com/agno-agi/agno/issues/12171"
BUTTON = {"type": "button", "text": {"type": "plain_text", "text": "Open in GitHub"}, "url": ISSUE}


def alert(shape, **fields):
    """A sanitized alert card as an integration posts it: a headline, a description, and a button to the issue."""
    card = {"type": "message", "subtype": "bot_message", "bot_id": "B0ALERTS", "username": "Common Room", **fields}
    description = {"type": "section", "text": {"type": "mrkdwn", "text": SYMPTOM}}
    labels = {"type": "section", "fields": [{"type": "mrkdwn", "text": "*Labels*\nbug"}]}
    if shape == "blocks only":
        header = {"type": "header", "text": {"type": "plain_text", "text": HEADLINE}}
        return {**card, "text": "", "blocks": [header, description, labels, {"type": "actions", "elements": [BUTTON]}]}
    if shape == "headline, and the rest in an attachment":
        attachment = {"fallback": HEADLINE, "text": SYMPTOM, "fields": [{"title": "Labels", "value": "bug"}]}
        attachment["actions"] = [{"type": "button", "text": "Open in GitHub", "url": ISSUE}]
        return {**card, "text": HEADLINE, "attachments": [attachment]}
    if shape == "headline, and the rest in rich text":
        report = [{"type": "text", "text": SYMPTOM + "\nLabels: bug\n"}]
        report.append({"type": "link", "url": ISSUE, "text": "Open in GitHub"})
        section = {"type": "rich_text_section", "elements": report}
        return {**card, "text": HEADLINE, "blocks": [{"type": "rich_text", "elements": [section]}]}
    # A headline as text and as the first block, and the rest in an attachment's blocks.
    header = {"type": "section", "text": {"type": "mrkdwn", "text": HEADLINE}}
    attachment = {"color": "#36a64f", "blocks": [{**description, "accessory": BUTTON}, labels]}
    return {**card, "text": HEADLINE, "blocks": [header], "attachments": [attachment]}


ALERT_SHAPES = [
    "blocks only",
    "headline, and the rest in an attachment",
    "headline, and the rest in attachment blocks",
    "headline, and the rest in rich text",
]


@pytest.mark.parametrize("shape", ALERT_SHAPES)
def test_an_alert_card_is_listed_and_read_with_its_description_and_its_button_link(tmp_path, slack, shape):
    posted = ts(40)
    FakeSlack.history["C0BUGS"].insert(0, alert(shape, ts=posted))
    FakeSlack.threads[posted] = [alert(shape, ts=posted)]
    # The index lists it, with how it starts.
    page = browse_source(source(), "run-1", slack=ACCESS)
    assert [entry["path"] for entry in page["data"]] == [posted, slack.report]
    assert page["data"][0]["preview"].startswith(HEADLINE + " " + SYMPTOM[:40])
    assert page["data"][0]["link"] == link(posted)
    # The full read holds the symptom, the labels and where the button leads; the headline is there once.
    thread = browse_source(source(), "run-1", path=posted, slack=ACCESS)
    content = thread["content"]
    assert "Common Room: " + HEADLINE in content and content.count(HEADLINE) == 1
    assert SYMPTOM in content and "SQLite" in content and "Zürich" in content
    assert "Open in GitHub: " + ISSUE in content and content.count(ISSUE) == 1
    assert "Labels" in content and "bug" in content
    # The evidence link stays the thread's permalink in Slack, and a Task can be proposed from the alert.
    assert thread["link"] == link(posted)
    db, call = managers(tmp_path, False)
    goal = asyncio.run(call("create", name="Product quality"))
    saved = asyncio.run(call("create_source", goal_id=goal["id"], type="slack", reference="#bugs"))
    proposal = {"title": "Fix SQLite memory search for non-ASCII text", "brief": SYMPTOM, "proposal_key": "alert"}
    proposal.update(evidence_links=[thread["link"]], evidence_hashes={thread["link"]: thread["content_hash"]})
    task = asyncio.run(call("intake", source_id=saved["id"], run_id="run-1", proposal=proposal))
    assert [item["link"] for item in task["evidence"]] == [link(posted)]


@pytest.mark.parametrize("shape", ALERT_SHAPES)
def test_the_same_card_posted_by_super_agent_itself_is_not_listed_or_read(slack, shape):
    own = alert(shape, ts=ts(40), bot_id=BOT_ID)
    FakeSlack.history["C0BUGS"].insert(0, own)
    FakeSlack.threads[own["ts"]] = [own]
    assert [entry["path"] for entry in browse_source(source(), "run-1", slack=ACCESS)["data"]] == [slack.report]
    assert browse_source(source(), "run-1", path=own["ts"], slack=ACCESS) == nothing_to_read(own["ts"])
    with pytest.raises(ValueError, match="cannot be read as evidence"):
        read_source(source(), "run-1", links=[link(own["ts"])], slack=ACCESS)


@pytest.mark.parametrize("typed", ["", "retry", "retry\nretry"])
def test_repeated_lines_in_a_rich_text_block_are_preserved(typed):
    section = {"type": "rich_text_preformatted", "elements": [{"type": "text", "text": "retry\nretry"}]}
    block = {"type": "rich_text", "elements": [section]}
    assert slack_source.slack_message_text({"text": typed, "blocks": [block]}) == "retry\nretry"


def test_what_a_message_shows_is_read_once(slack):
    text = slack_source.slack_message_text
    # A message a person typed carries its text again as a rich text block.
    typed = [{"type": "rich_text_section", "elements": [{"type": "text", "text": "export is broken"}]}]
    assert (
        text({"text": "export is broken", "blocks": [{"type": "rich_text", "elements": typed}]}) == "export is broken"
    )
    assert text({"text": "", "blocks": [{"type": "rich_text", "elements": typed}]}) == "export is broken"
    # A person's link, mention, emoji and numbered list are the same text in both, so they are read once.
    said = "see <https://x.dev/run/42|the run> <@U0BOB> :fire:\n1. export\n2. import"
    parts = [{"type": "text", "text": "see "}, {"type": "link", "url": "https://x.dev/run/42", "text": "the run"}]
    parts += [{"type": "text", "text": " "}, {"type": "user", "user_id": "U0BOB"}, {"type": "text", "text": " "}]
    items = [
        {"type": "rich_text_section", "elements": [{"type": "text", "text": word}]} for word in ("export", "import")
    ]
    mirror = [{"type": "rich_text_section", "elements": [*parts, {"type": "emoji", "name": "fire"}]}]
    mirror.append({"type": "rich_text_list", "style": "ordered", "elements": items})
    assert text({"text": said, "blocks": [{"type": "rich_text", "elements": mirror}]}) == said
    # An app's headline with its report in rich text: the report is read, with a bare link as its address.
    report = [
        {"type": "text", "text": "Export fails on large files. "},
        {"type": "link", "url": "https://x.dev/run/42"},
    ]
    block = {"type": "rich_text", "elements": [{"type": "rich_text_section", "elements": report}]}
    assert text({"text": "Run 42 failed", "blocks": [block]}) == (
        "Run 42 failed\nExport fails on large files. https://x.dev/run/42"
    )
    # An app's text that repeats its blocks is kept once; a short value that is also a word of the text is kept.
    fields = {"type": "section", "fields": [{"type": "mrkdwn", "text": "open"}]}
    deploy = {"type": "section", "text": {"type": "mrkdwn", "text": "Deploy of the export service finished"}}
    shown = text({"text": "Deploy of the export service finished: open the log", "blocks": [deploy, fields]})
    assert shown == "Deploy of the export service finished: open the log\nopen"
    # A button with no link, a divider and an image show nothing to read.
    press = {"type": "button", "text": {"type": "plain_text", "text": "Acknowledge"}, "action_id": "ack"}
    assert text({"text": "", "blocks": [{"type": "divider"}, {"type": "actions", "elements": [press]}]}) == ""
    # A linked title, context and a fallback when an attachment shows nothing else.
    attachment = {"title": "Run 42", "title_link": "https://ci.example.com/42", "fallback": "Run 42 failed"}
    context = {"type": "context", "elements": [{"type": "mrkdwn", "text": "main, 2 minutes ago"}]}
    assert text({"text": "", "blocks": [context], "attachments": [attachment, {"fallback": "Run 42 failed"}]}) == (
        "main, 2 minutes ago\nRun 42: https://ci.example.com/42\nRun 42 failed"
    )


@pytest.mark.parametrize(
    ("element", "markup"),
    [
        ({"type": "emoji", "name": "wave", "skin_tone": 3}, ":wave::skin-tone-3:"),
        ({"type": "emoji", "name": "wave::skin-tone-3", "skin_tone": 3}, ":wave::skin-tone-3:"),
        (
            {"type": "date", "timestamp": 1700000000, "format": "{date_short}", "fallback": "Nov 14"},
            "<!date^1700000000^{date_short}|Nov 14>",
        ),
        (
            {"type": "date", "timestamp": 1700000000, "format": "{date_short}", "url": "https://example.com/event"},
            "<!date^1700000000^{date_short}^https://example.com/event|Nov 14>",
        ),
    ],
)
def test_typed_emoji_and_dates_are_read_once(element, markup):
    section = {
        "type": "rich_text_section",
        "elements": [
            {"type": "text", "text": "Before "},
            element,
            {"type": "text", "text": " after"},
        ],
    }
    typed = f"Before {markup} after"
    assert (
        slack_source.slack_message_text({"text": typed, "blocks": [{"type": "rich_text", "elements": [section]}]})
        == typed
    )


def test_a_post_that_shows_nothing_is_not_listed_so_a_scan_does_not_fail_on_it(slack):
    # An integration posts an image and a divider with an empty text.
    silent = {"type": "message", "subtype": "bot_message", "bot_id": "B0DEPLOY", "text": ""}
    silent["blocks"] = [{"type": "divider"}, {"type": "image", "image_url": "https://example.com/chart.png"}]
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
    assert browse_source(source(), "run-1", path=reply["ts"], slack=ACCESS) == nothing_to_read(reply["ts"])
    with pytest.raises(ValueError, match="cannot be read as evidence"):
        read_source(source(), "run-1", links=[link(reply["ts"])], slack=ACCESS)


def test_a_listed_thread_with_nothing_a_person_wrote_is_skipped_and_is_no_evidence(slack):
    # An alert with blocks and no text, and under it only the bot's own reply.
    alert = ts(120)
    parent = {"type": "message", "subtype": "bot_message", "bot_id": "B0ALERTS", "username": "Alerts", "text": ""}
    parent.update(ts=alert, thread_ts=alert, reply_count=1)
    FakeSlack.history["C0BUGS"] = [parent, *FakeSlack.history["C0BUGS"]]
    answer = {"type": "message", "user": BOT_USER, "bot_id": BOT_ID, "text": "Looking into it.", "ts": ts(100)}
    FakeSlack.threads[alert] = [parent, {**answer, "thread_ts": alert}]
    listed = browse_source(source(), "run-1", slack=ACCESS)["data"]
    assert [(entry["preview"], entry["replies"]) for entry in listed if entry["path"] == alert] == [("", 1)]
    # Reading it is not an error, so the Routine run goes on to the other threads.
    assert browse_source(source(), "run-1", path=alert, slack=ACCESS) == nothing_to_read(alert)
    # It still cannot be cited: a proposal needs a thread a person wrote in.
    with pytest.raises(ValueError, match="cannot be read as evidence"):
        read_source(source(), "run-1", links=[link(alert)], slack=ACCESS)
    assert link(alert) not in json.dumps(read_source(source(), "run-1", slack=ACCESS))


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
    assert browse_source(source(), "run-1", path=slack.offer, slack=ACCESS) == nothing_to_read(slack.offer)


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
    from agno.company.sources import SourceUnavailable

    assert not isinstance(refused.value, SourceUnavailable)
    progress = {"tool_name": "read_goal_source", "tool_args": {"source_id": "repo"}, "result": {"data": []}}
    run = {"metadata": {"template": "intake", "goal_id": "triage"}, "tools": [progress, tool]}
    assert _routine_failure(run).startswith("read_goal_source failed: The Slack app lacks")
    FakeSlack.refuse = {"conversations.history": {"error": "not_in_channel"}}
    with pytest.raises(ValueError, match="The Slack bot is not in this channel"):
        browse_source(source(), "run-1", slack=ACCESS)


def test_only_later_tasks_for_the_rejected_threads_recover_a_grouped_proposal(slack):
    first, second = link(slack.old), link(slack.report)

    def proposal(*links, source_id="bugs"):
        return dict(tool_name="intake_goal_source", tool_args=dict(source_id=source_id, evidence_links=list(links)))

    refused = dict(proposal(first, second), tool_call_error=True, result="Cite one Slack thread per Task proposal")
    saved = dict(proposal(first), result={"id": "task-1"})
    matched = dict(proposal(second), result={"id": "task-2"})
    assert _routine_failure({"tools": [refused, saved, matched]}) is None
    assert _routine_failure({"tools": [matched, refused, saved]})
    for unrelated in (
        saved,
        dict(proposal(second, source_id="other"), result={"id": "task-2"}),
        dict(proposal(second), result={}),
        dict(matched, tool_call_error=True),
    ):
        assert _routine_failure({"tools": [refused, saved, unrelated]})


def test_what_a_person_is_told_when_slack_cannot_be_read():
    with pytest.raises(ValueError, match="needs a Slack interface on AgentOS"):
        browse_source(source(), "run-1", slack=SlackAccess(interfaces=[]))
    with pytest.raises(ValueError, match="needs a Slack interface on AgentOS"):
        browse_source(source(), "run-1")
    with pytest.raises(ValueError, match="The Slack bot is not in #private-plans. Invite it"):
        browse_source(source("#private-plans"), "run-1", slack=ACCESS)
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
        # The declared Source is the answer, and from now on it is kept on the channel its name stands for.
        assert row["id"] == "declared" and row["config"] == {"channel_id": "C0BUGS", "team_id": "T0ACME"}
        # The default window written out is the same window.
        same = await call("add_source", executor_id="superagent", config={"lookback_hours": 24}, **asked)
        assert same["id"] == "declared"
        # Another window for the same channel is still a conflict.
        with pytest.raises(ValueError, match="already reads #bugs on this Goal, with lookback_hours 24"):
            await call("add_source", executor_id="superagent", config={"lookback_hours": 48}, **asked)
        rows = await db.get_sources(goal_id=goal["id"]) if use_async else db.get_sources(goal_id=goal["id"])
        assert rows[1] == 1

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("declared", [{"lookback_hours": 24}, {"team_id": "T0ACME"}, {}])
def test_one_channel_is_one_source_on_a_goal_however_it_is_named(tmp_path, slack, use_async, declared):
    db, call = managers(tmp_path, use_async)

    async def count(goal):
        rows = await db.get_sources(goal_id=goal["id"]) if use_async else db.get_sources(goal_id=goal["id"])
        return rows[1]

    async def run():
        asked = dict(type="slack", executor_type="team", executor_id="superagent", run_id="run-1")
        # The cookbook's Goal: the channel declared in code, by name, with the default window written out.
        first = await call("create", name="Product quality")
        row = {**source(**declared), "id": "declared", "goal_id": first["id"], "user_id": None}
        row = {**row, "created_at": int(time.time()), "updated_at": None, "deleted_at": None}
        await db.create_source(row) if use_async else db.create_source(row)
        # "Monitor #bugs" and "monitor this channel" both get the declared Source.
        for reference in ("#bugs", "C0BUGS"):
            assert (await call("add_source", goal_id=first["id"], reference=reference, **asked))["id"] == "declared"
        assert await count(first) == 1
        # A Goal that declares the channel by its ID, asked for by name.
        second = await call("create", name="Support")
        by_id = {**row, "id": "declared-by-id", "goal_id": second["id"], "reference": "C0BUGS"}
        await db.create_source(by_id) if use_async else db.create_source(by_id)
        assert (await call("add_source", goal_id=second["id"], reference="#bugs", **asked))["id"] == "declared-by-id"
        # A channel added in chat, renamed, and asked for again in the channel itself.
        third = await call("create", name="Docs")
        added = await call("add_source", goal_id=third["id"], reference="#random", **asked)
        FakeSlack.channels[1] = {"id": "C0RANDOM", "name": "watercooler", "name_normalized": "watercooler"}
        again = await call("add_source", goal_id=third["id"], reference="C0RANDOM", **asked)
        assert (again["id"], again["reference"]) == (added["id"], "#random")
        assert await count(third) == 1

    asyncio.run(run())


def test_a_source_is_bound_to_the_channel_that_has_the_name_now(slack):
    # The channel list was read a moment ago. Then #bugs is renamed and another channel takes the name.
    browse_source(source(), "run-1", slack=ACCESS)
    FakeSlack.channels = [
        {"id": "C0BUGS", "name": "triage", "name_normalized": "triage"},
        {"id": "C0RANDOM", "name": "bugs", "name_normalized": "bugs"},
    ]
    assert bind_slack_channel("#bugs", None, ACCESS) == ("#bugs", {"channel_id": "C0RANDOM", "team_id": "T0ACME"})


@pytest.mark.parametrize("use_async", [False, True])
def test_a_channel_given_by_its_id_is_stored_under_its_name(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        created = await call("create_source", goal_id=goal["id"], type="slack", reference="C0BUGS")
        assert (created["reference"], created["config"]) == ("#bugs", {"channel_id": "C0BUGS", "team_id": "T0ACME"})
        asked = dict(goal_id=goal["id"], type="slack", executor_type="team", executor_id="superagent", run_id="run-1")
        added = await call("add_source", reference="C0RANDOM", **asked)
        assert (added["reference"], added["config"]["channel_id"]) == ("#random", "C0RANDOM")
        # The same channel asked for by name is the Source that exists.
        assert (await call("add_source", reference="#random", **asked))["id"] == added["id"]
        # Asked from a Slack conversation whose workspace ID is not the one the bot's token reports.
        elsewhere = await call("add_source", reference="#random", slack_team_id="T0WORKSPACE", **asked)
        assert elsewhere["id"] == added["id"]
        assert (await call("list_sources", goal_id=goal["id"]))[1] == 2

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
        # Grouping two threads would let the second one become a new Task on the next scan.
        links = [link(slack.old), link(slack.report)]
        grouped = dict(
            title="Fix exports",
            brief="Two reports of broken exports",
            proposal_key="exports",
            evidence_links=links,
            evidence_hashes={url: "0" * 64 for url in links},
        )
        with pytest.raises(ValueError, match="one Slack thread per Task"):
            await call("intake", source_id=saved["id"], run_id="grouped", proposal=grouped)
        assert (await call("list_tasks", goal_id=goal["id"]))[1] == 0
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
def test_a_channel_the_bot_has_not_joined_creates_no_source_and_no_task(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        with pytest.raises(ValueError, match="Invite me to #secret, then ask me again."):
            await call("create_source", goal_id=goal["id"], type="slack", reference="#secret")
        assert (await call("list_sources", goal_id=goal["id"]))[1] == 0
        # A Source declared in code for it is stored all the same, and reads nothing until the bot is invited.
        row = {**source("#secret"), "id": "declared", "goal_id": goal["id"], "user_id": None}
        row = {**row, "created_at": int(time.time()), "updated_at": None, "deleted_at": None}
        created = db.create_source(row)
        if use_async:
            await created
        thread = link(slack.chatter, "C0SECRET")
        proposal = {
            "title": "Fix the login page",
            "brief": "Alice reports the login page is down.",
            "proposal_key": "login",
            "evidence_links": [thread],
            "evidence_hashes": {thread: "0" * 64},
        }
        with pytest.raises(ValueError, match="The Slack bot is not in #secret"):
            await call("browse_source", source_id="declared", run_id="run-1")
        with pytest.raises(ValueError, match="The Slack bot is not in #secret"):
            await call("intake", source_id="declared", run_id="run-1", proposal=proposal)
        assert (await call("list_tasks", goal_id=goal["id"]))[1] == 0

    asyncio.run(run())


# ----------------------------------------------------------------- from chat and over HTTP


@pytest.fixture
def policy(tmp_path):
    """A deployment with a Slack interface."""
    value = PolicySystem(tmp_path)
    value.os.interfaces.extend(INTERFACES)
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
    # Another window for the same channel is still a conflict, and nothing is added.
    with pytest.raises(ValueError, match="already reads #bugs on this Goal, with lookback_hours 48"):
        add()
    assert policy.db.get_sources(goal_id=goal["id"])[1] == 1


@pytest.mark.parametrize("use_async", [False, True])
def test_super_agent_adds_a_channel_by_name_for_a_person_in_chat(policy, use_async):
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
    assert row["note"].startswith(
        "This Goal has a Slack channel Source, and anyone in the channel can write a message."
    )
    assert "unless the policy names every Slack channel and GitHub Source of the Goal in source_ids" in row["note"]
    listing = tools.alist_goal_sources(goal["id"]) if use_async else None
    listed = json.loads(asyncio.run(listing) if use_async else tools.list_goal_sources(goal["id"]))["data"]
    assert [item["reads"] for item in listed] == [row["reads"]]
    # The same request again, with the type named, returns the Source that exists.
    assert json.loads(add("#bugs", type="slack", config={"lookback_hours": 48}))["id"] == row["id"]
    # A channel the bot has not joined is refused before anything is saved, with what to do next.
    with pytest.raises(ValueError, match="^Invite me to #secret, then ask me again.$"):
        add("#secret")
    with pytest.raises(ValueError, match="^Invite me to #secret, then ask me again.$"):
        add("#secret", type="slack")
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


def test_the_source_api_binds_a_channel_the_bot_is_in_and_refuses_one_it_is_not(policy):
    goal = policy.manager.create(name="Product quality", user_id="alice")
    body = {"goal_id": goal["id"], "type": "slack", "reference": "#secret"}
    refused = policy.client.post("/company/sources", json=body, headers=headers(SOURCE_SCOPES))
    assert refused.status_code == 422 and "Invite me to #secret, then ask me again." in refused.text, refused.text
    assert policy.db.get_sources(goal_id=goal["id"])[1] == 0
    # A channel ID sent with the request does not choose the channel: the name does.
    body = {"goal_id": goal["id"], "type": "slack", "reference": "#bugs", "config": {"channel_id": "C0RANDOM"}}
    created = policy.client.post("/company/sources", json=body, headers=headers(SOURCE_SCOPES))
    assert created.status_code == 201, created.text
    assert created.json()["config"] == {"channel_id": "C0BUGS", "team_id": "T0ACME"}
    # A channel given by its ID is stored under its name.
    body = {"goal_id": goal["id"], "type": "slack", "reference": "C0RANDOM"}
    by_id = policy.client.post("/company/sources", json=body, headers=headers(SOURCE_SCOPES))
    assert by_id.status_code == 201, by_id.text
    assert (by_id.json()["reference"], by_id.json()["config"]["channel_id"]) == ("#random", "C0RANDOM")


def test_edit_channel_reference_config_and_permissions(policy):
    goal = policy.manager.create(name="Support")
    row = policy.manager.create_source(goal_id=goal["id"], type="slack", reference="#bugs")
    url = "/company/sources/" + row["id"]
    auth = headers(SOURCE_SCOPES)

    def patch(body):
        return policy.client.patch(url, headers=auth, json=body)

    assert policy.client.patch(url, headers=headers(["sources:read"]), json={"reference": "#random"}).status_code == 403
    response = patch({"reference": "C0RANDOM", "config": {"lookback_hours": 12}})
    assert response.status_code == 200, response.text
    edited = response.json()
    assert (edited["reference"], edited["id"], edited["goal_id"]) == ("#random", row["id"], goal["id"])
    assert edited["config"]["channel_id"] == "C0RANDOM" and edited["config"]["lookback_hours"] == 12
    assert patch({}).json() == edited
    for invalid in (
        {"config": {"lookback_hours": 0}},
        {"reference": None},
        {"config": {"channel_id": "C0BUGS"}},
        {"goal_id": "other"},
        {"type": "git"},
        {"credential_ref": "another"},
    ):
        assert patch(invalid).status_code == 422
    assert patch({}).json() == edited
    policy.manager.create_source(goal_id=goal["id"], type="slack", reference="#bugs")
    assert patch({"reference": "#bugs"}).status_code == 409
    reset = patch({"config": None}).json()
    assert reset["reference"] == "#random" and reset["config"]["channel_id"] == "C0RANDOM"
    assert "lookback_hours" not in reset["config"]
    listed = policy.client.get("/company/sources", params={"goal_id": goal["id"]}, headers=headers(["sources:read"]))
    assert next(s for s in listed.json()["data"] if s["id"] == row["id"]) == reset


# ----------------------------------------------------------------- the three ways to set a channel up


def proposal_from(manager, source_id, thread_ts, run_id="run-1"):
    """What a Routine run does with one thread: read it, then propose a Task with it as evidence."""
    thread = manager.browse_source(source_id, run_id, path=thread_ts)
    proposal = {
        "title": "Fix the 500 on large exports",
        "brief": "Bob reports that " + SENTENCE + ".",
        "proposal_key": thread_ts,
        "evidence_links": [thread["link"]],
        "evidence_hashes": {thread["link"]: thread["content_hash"]},
    }
    return manager.intake(source_id=source_id, run_id=run_id, proposal=proposal)


def slack_conversation(channel="C0BUGS", name="bugs", team="T0ACME"):
    """A signed-in chat as the Slack interface starts it: its own metadata and context for a message in a channel."""
    event = EventContext(
        run_id="chat-run",
        session_id="chat-session",
        channel=channel,
        thread_ts="1796500000.000100",
        message_ts="1796500000.000100",
        owner="U0ALICE",
        user_id="alice",
        entity_id="superagent",
        team_id=team,
        channel_name=name,
        event={"user": "U0ALICE"},
    )
    started = _run_kwargs(
        event, SimpleNamespace(entity=object(), company=None, generated_views=False), ((), (), (), ())
    )
    context = chat()
    context.metadata, context.dependencies = started["metadata"], started["dependencies"]
    assert context.dependencies["Slack channel_id"] == channel and context.metadata["slack_team_id"] == team
    return context


def monitor(policy, reference, context, name="Bug watch"):
    """What Super Agent calls for "monitor this": one Goal with the channel as its Source and a Routine that reads it."""
    routine = Routine(name="watch", instructions="Read the channel and propose fixes.", cron_expr="0 * * * *")
    call = company_tools(policy).acreate_company_goal(
        name,
        sources=[Source(type="slack", reference=reference)],
        routines=[routine],
        _agno_agent=Agent(id="superagent"),
        _agno_run_context=context,
    )
    return json.loads(asyncio.run(call))


def test_a_channel_declared_on_a_source_in_python_needs_no_other_setting(policy, slack):
    # company = CompanyConfig(model=model, goals=goals), and the channel on the Goal's Source.
    declared = Goal(id="product-quality", name="Product quality", sources=[Source(type="slack", reference="#bugs")])
    row = asyncio.run(
        arehydrate_goal(policy.db, declared, policy.os.registry, schedule_db=policy.db, agent_os=policy.os)
    )
    (saved,) = policy.db.get_sources(goal_id=row["id"])[0]
    assert (saved["type"], saved["reference"], saved["config"]) == ("slack", "#bugs", {})
    manager = CompanyManager(policy.db, slack=slack_access(policy.os))
    index = manager.browse_source(saved["id"], "run-1")
    assert [entry["path"] for entry in index["data"]] == [slack.report]
    # The first read keeps the workspace and channel the name stood for.
    assert policy.db.get_source(saved["id"])["config"] == {"channel_id": "C0BUGS", "team_id": "T0ACME"}
    task = proposal_from(manager, saved["id"], slack.report)
    assert task["status"] == "backlog" and [item["link"] for item in task["evidence"]] == [link(slack.report)]


def test_monitor_this_channel_in_slack_uses_the_conversations_channel_and_workspace(policy, slack):
    # Asked in #bugs. Super Agent gives the channel ID it has in its context.
    here = slack_conversation()
    created = monitor(policy, here.dependencies["Slack channel_id"], here)
    (saved,) = policy.db.get_sources(goal_id=created["id"])[0]
    assert (saved["type"], saved["reference"]) == ("slack", "#bugs")
    stored = {key: value for key, value in saved["config"].items() if key != "metadata"}
    assert stored == {"channel_id": "C0BUGS", "team_id": "T0ACME"}
    assert created["sources"][0]["reads"].startswith("Only threads started in #bugs in the last 24 hours")
    # The normal setup: a Goal, its Source and a Routine on a schedule, whose proposals wait for a person.
    (routine_id,) = created["metadata"]["routine_ids"]
    assert policy.db.get_schedule(routine_id)["cron_expr"] == "0 * * * *"
    assert stored_policy(policy, routine_id) == (False, None)
    task = proposal_from(CompanyManager(policy.db, slack=slack_access(policy.os)), saved["id"], slack.report)
    assert task["status"] == "backlog" and [item["link"] for item in task["evidence"]] == [link(slack.report)]
    # The channel's name from the context is the same channel.
    by_name = company_tools(policy).add_goal_source(
        created["id"], here.dependencies["Slack channel"], _agno_agent=Agent(id="superagent"), _agno_run_context=here
    )
    assert json.loads(by_name)["id"] == saved["id"]


def test_monitor_this_channel_works_when_slack_names_the_workspace_differently_than_the_bot(policy, slack):
    # One bot. The message's workspace ID is not the one the bot's token reports, as on an org-wide install.
    here = slack_conversation(team="T0WORKSPACE")
    for tool in ("sync", "async"):
        tools = company_tools(policy)
        goal = policy.manager.create(name="Quality " + tool, user_id="alice")
        arguments = dict(_agno_agent=Agent(id="superagent"), _agno_run_context=here)
        if tool == "sync":
            row = json.loads(tools.add_goal_source(goal["id"], "C0BUGS", **arguments))
        else:
            row = json.loads(asyncio.run(tools.aadd_goal_source(goal["id"], "C0BUGS", **arguments)))
        stored = {key: value for key, value in row["config"].items() if key != "metadata"}
        assert (row["reference"], stored) == ("#bugs", {"channel_id": "C0BUGS", "team_id": "T0ACME"})
        # A workspace the request itself names is still checked against the bot's.
        with pytest.raises(ValueError, match="in another Slack workspace than the Slack interface is in"):
            tools.add_goal_source(goal["id"], "#random", config={"team_id": "T0WORKSPACE"}, **arguments)


def test_monitor_this_channel_picks_the_bot_of_the_conversations_workspace(policy, slack):
    # Two bots are attached. The conversation is in the other workspace, in its own #bugs.
    policy.os.interfaces.append(OTHER)
    there = slack_conversation(channel="C9BUGS", team="T0OTHER")
    created = monitor(policy, "C9BUGS", there)
    (saved,) = policy.db.get_sources(goal_id=created["id"])[0]
    stored = {key: value for key, value in saved["config"].items() if key != "metadata"}
    assert (saved["reference"], stored) == ("#bugs", {"channel_id": "C9BUGS", "team_id": "T0OTHER"})
    # The synchronous tool, given only the channel ID, takes it for a Slack channel of the same workspace.
    again = company_tools(policy).add_goal_source(
        created["id"], "C9BUGS", _agno_agent=Agent(id="superagent"), _agno_run_context=there
    )
    assert json.loads(again)["id"] == saved["id"]
    # From a conversation that is not in Slack, no bot is picked.
    with pytest.raises(ValueError, match="Several Slack bots are attached"):
        monitor(policy, "#bugs", chat(), name="Another watch")


@pytest.mark.parametrize("elsewhere", ["web chat", "another Slack channel"])
def test_monitor_a_named_channel_from_another_conversation(policy, slack, elsewhere):
    # "Monitor #bugs", said in the web chat or in #random.
    context = chat() if elsewhere == "web chat" else slack_conversation(channel="C0RANDOM", name="random")
    created = monitor(policy, "#bugs", context)
    (saved,) = policy.db.get_sources(goal_id=created["id"])[0]
    stored = {key: value for key, value in saved["config"].items() if key != "metadata"}
    assert (saved["reference"], stored) == ("#bugs", {"channel_id": "C0BUGS", "team_id": "T0ACME"})
    (routine_id,) = created["metadata"]["routine_ids"]
    assert stored_policy(policy, routine_id) == (False, None)
    task = proposal_from(CompanyManager(policy.db, slack=slack_access(policy.os)), saved["id"], slack.report)
    assert task["status"] == "backlog"


@pytest.mark.parametrize("reference", ["#secret", "C0SECRET"])
def test_monitoring_a_channel_the_bot_has_not_joined_says_to_invite_it_and_saves_nothing(policy, slack, reference):
    asked = "#secret" if reference == "#secret" else "that channel"
    with pytest.raises(ValueError, match=f"^Invite me to {asked}, then ask me again.$"):
        monitor(policy, reference, slack_conversation(channel="C0RANDOM", name="random"))
    assert policy.db.get_goals()[1] == 0 and policy.db.get_sources()[1] == 0
    assert not [method for method, _ in FakeSlack.calls if method.startswith("conversations.")]


def test_monitor_this_channel_in_the_reports_channel_is_refused(policy, slack, monkeypatch):
    # Asked in #agentos, where Super Agent posts its own reports.
    reports_on(policy.os, monkeypatch)
    with pytest.raises(ValueError, match="#agentos is the channel Super Agent posts its own reports to"):
        monitor(policy, "C0AGENT", slack_conversation(channel="C0AGENT", name="agentos"))
    assert policy.db.get_goals()[1] == 0 and policy.db.get_sources()[1] == 0


def reports_on(agent_os, monkeypatch, channel="#agentos"):
    """Turn Super Agent's reports on as a template does: the setting with its defaults, the channel in the environment."""
    agent_os._manager.config.proactive = Proactive()
    monkeypatch.setenv("AGENTOS_PROACTIVE_CHANNEL", channel)


@pytest.mark.parametrize("resolved", [False, True])
def test_the_reports_channel_named_only_in_the_environment_gives_no_task_and_no_history_read(
    policy, slack, monkeypatch, resolved
):
    # The bot is a member of #agentos, and a person posted a report there.
    reports_on(policy.os, monkeypatch)
    if resolved:
        # What the reports resolved at startup: their interface and the channel's ID. The channel is then renamed.
        policy.os._proactive_destination = SimpleNamespace(
            channel="#agentos", channel_id="C0AGENT", interface=INTERFACES[0], problem=None
        )
        FakeSlack.channels[2] = {"id": "C0AGENT", "name": "agent-reports", "name_normalized": "agent-reports"}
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
    # With the reports off, the same channel is a channel like any other.
    policy.os._manager.config.proactive = None
    assert (
        CompanyManager(policy.db, slack=slack_access(policy.os)).browse_source("declared", "run-1")["total_count"] == 1
    )


class ReportsSlack:
    """The Slack interface Super Agent reports through: the same bot and workspace the reader's stand-in answers for."""

    type, token, ssl, prefix = "slack", "xoxb-test", None, "/slack"

    def __init__(self, team):
        self.team, self.asked = team, []
        self.ctx = SimpleNamespace(web=lambda: self)

    async def auth_test(self):
        self.asked.append("auth.test")
        return {"ok": True, "user_id": BOT_USER}

    async def conversations_list(self, **arguments):
        self.asked.append("conversations.list")
        return {"ok": True, "channels": [{**channel, "is_member": True} for channel in FakeSlack.channels]}


def test_the_channel_the_reports_resolved_is_never_a_source_also_after_a_rename(tmp_path, slack, monkeypatch):
    # A template's setup: proactive=True, and the channel only in the environment.
    monkeypatch.setenv(proactive.CHANNEL_ENV, "#agentos")
    db = SqliteDb(db_file=str(tmp_path / "os.db"))
    agent_os = AgentOS(
        id="template",
        db=db,
        manager=OSManager(model=ScriptedModel(), access_docs=False, proactive=True),
        # No setting names a channel. The bot is a member of the reports channel, as it must be to post there.
        company=CompanyConfig(model=ScriptedModel()),
        scheduler=True,
        telemetry=False,
    )
    app = agent_os.get_app()
    reporter = ReportsSlack(agent_os.manager)
    agent_os.interfaces.append(reporter)
    assert agent_os._manager.config.proactive.channel is None
    # The reports' own lookup, as AgentOS runs it at startup, finds the channel.
    asyncio.run(proactive._acheck_destination(agent_os))
    found = agent_os._proactive_destination
    assert (found.channel, found.channel_id, found.interface, found.problem) == ("#agentos", "C0AGENT", reporter, None)
    assert reporter.asked == ["auth.test", "conversations.list"]
    # The channel is renamed. The environment still holds the old name, which no channel has now.
    FakeSlack.channels[2] = {"id": "C0AGENT", "name": "agent-reports", "name_normalized": "agent-reports"}
    assert asyncio.run(proactive._aresolve_destination(agent_os)) is found
    access = slack_access(agent_os)
    assert (list(access.excluded), access.reporter) == (["#agentos", "C0AGENT"], reporter)
    # A person posted a report in it as a top-level message. No Source reads it, under either name.
    manager = CompanyManager(db, slack=lambda: slack_access(agent_os))
    goal = manager.create(name="Product quality", user_id="alice")
    thread = link(slack.chatter, "C0AGENT")
    proposal = {
        "title": "Fix the login page",
        "brief": "Alice reports the login page is down.",
        "proposal_key": "login",
        "evidence_links": [thread],
        "evidence_hashes": {thread: "0" * 64},
    }
    # No lifespan: the scheduler and the interfaces are not started.
    client = TestClient(app)
    for name, config in (("#agent-reports", {}), ("#agentos", {"channel_id": "C0AGENT", "team_id": "T0ACME"})):
        refusal = f"{name} is the channel Super Agent posts its own reports to"
        body = {"goal_id": goal["id"], "type": "slack", "reference": name}
        refused = client.post("/company/sources", json=body)
        if name == "#agent-reports":
            assert refused.status_code == 422 and refusal in refused.text, refused.text
        else:
            # The old name stands for no channel now.
            assert refused.status_code == 422 and "Invite me to #agentos, then ask me again." in refused.text, (
                refused.text
            )
        # A Source row that is there all the same, as from a declaration or from before the reports were turned on.
        row = {**source(name, **config), "id": "declared-" + name[1:], "goal_id": goal["id"], "user_id": None}
        db.create_source({**row, "created_at": int(time.time()), "updated_at": None, "deleted_at": None})
        with pytest.raises(ValueError, match=refusal):
            manager.browse_source(row["id"], "run-1")
        with pytest.raises(ValueError, match=refusal):
            manager.browse_source(row["id"], "run-1", path=slack.chatter)
        with pytest.raises(ValueError, match=refusal):
            manager.intake(source_id=row["id"], run_id="run-1", proposal=proposal)
    # Asked for by its channel ID, as "monitor this channel" said in the reports channel gives it.
    by_id = client.post("/company/sources", json={"goal_id": goal["id"], "type": "slack", "reference": "C0AGENT"})
    assert (
        by_id.status_code == 422 and "#agent-reports is the channel Super Agent posts its own reports to" in by_id.text
    )
    assert db.get_sources(goal_id=goal["id"])[1] == 2 and db.get_tasks(goal_id=goal["id"])[1] == 0
    assert not [method for method, _ in FakeSlack.calls if method.startswith("conversations.")]
    db.close()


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
    # The channel ID and its name refer to the same destination, whatever the lookback window.
    policy.manager.edit_source(saved["id"], reference="C0BUGS", config={"lookback_hours": 12})
    _, task = slack_proposal(policy, goal_id, created.json()["id"], slack, saved)
    FakeSlack.calls.clear()
    outcome = policy.outcome(policy.tick(), task["id"])
    record = policy.db.get_task(task["id"])
    assert record["status"] != "backlog" and receipts(record), outcome
    # The acceptance read the thread again through the Slack interface on AgentOS.
    assert ("conversations.replies", {"channel": "C0BUGS", "ts": slack.report, "limit": 200}) in FakeSlack.calls


def test_changed_slack_channel_waits_until_the_policy_is_saved_again(policy, slack):
    goal_id = policy.manager.create(name="Support")["id"]
    source = policy.manager.create_source(goal_id=goal_id, type="slack", reference="#random")
    allow = {"source_ids": [source["id"]]}
    routine = policy.api_routine(goal_id, policy=allow).json()
    url = "/company/routines/" + routine["id"]
    auth = headers(SOURCE_SCOPES)

    edit = policy.client.patch("/company/sources/" + source["id"], json={"reference": "#bugs"}, headers=auth)
    assert edit.status_code == 200, edit.text
    _, task = slack_proposal(policy, goal_id, routine["id"], slack, source)
    renamed = policy.client.patch(url, json={"instructions": "Triage bug reports."}, headers=auth)
    assert renamed.status_code == 200, renamed.text
    held = policy.outcome(policy.tick(), task["id"])
    assert held["status"] == "skipped" and "#bugs" in held["reason"]
    assert policy.db.get_task(task["id"])["job_id"] is None

    approved = policy.client.patch(url, json={"auto_accept": allow}, headers=auth)
    assert approved.status_code == 200, approved.text
    assert policy.outcome(policy.tick(), task["id"])["status"] == "accepted"


def test_archiving_the_slack_source_does_not_release_its_proposals(policy, slack):
    goal_id = policy.manager.create(name="Docs", user_id="alice")["id"]
    routine_id = policy.api_routine(goal_id).json()["id"]
    saved, task = slack_proposal(policy, goal_id, routine_id, slack)
    assert policy.outcome(policy.tick(), task["id"])["status"] == "skipped"
    # Someone removes the noisy Source while its proposal waits in Backlog.
    assert policy.manager.archive_source(saved["id"])
    outcome = policy.outcome(policy.tick(), task["id"])
    assert outcome["status"] == "skipped"
    assert outcome["reason"].startswith("A proposal from a Slack channel waits for a person to accept it")
    record = policy.db.get_task(task["id"])
    assert record["status"] == "backlog" and not receipts(record)


# ----------------------------------------------------------------- one channel, one thread, however they are reached


def source_row(goal_id, source_id, reference="#bugs", channel="C0BUGS", created_at=None, **config):
    """A stored Slack Source bound to a channel, as chat or the Source API saves it."""
    row = source(reference, channel_id=channel, team_id="T0ACME", **config)
    created_at = created_at or int(time.time())
    return {**row, "id": source_id, "goal_id": goal_id, "user_id": None, "created_at": created_at} | {
        "updated_at": None,
        "deleted_at": None,
    }


CHAT = dict(type="slack", executor_type="team", executor_id="superagent", run_id="run-1")


@pytest.mark.parametrize("use_async", [False, True])
def test_a_channel_added_in_chat_and_through_the_source_api_is_one_source(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        added = await call("add_source", goal_id=goal["id"], reference="#bugs", **CHAT)
        # The Source API is given the same channel, by name and then by its ID.
        for reference in ("#bugs", "C0BUGS"):
            again = await call("create_source", goal_id=goal["id"], type="slack", reference=reference)
            assert again["id"] == added["id"]
        rows = await db.get_sources(goal_id=goal["id"]) if use_async else db.get_sources(goal_id=goal["id"])
        assert rows[1] == 1
        # Another window for the channel is refused through either way in.
        for method, extra in (("create_source", {"type": "slack"}), ("add_source", CHAT)):
            with pytest.raises(ValueError, match="already reads #bugs on this Goal, with lookback_hours 24"):
                await call(method, goal_id=goal["id"], reference="#bugs", config={"lookback_hours": 48}, **extra)

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_one_thread_is_one_task_through_two_sources_that_read_the_same_channel(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        # Two rows for one channel, as an earlier deployment left them: one by name, one declared by ID.
        rows = [source_row(goal["id"], "by-name"), source_row(goal["id"], "by-id")]
        rows[1] = {**rows[1], "reference": "C0BUGS", "config": {}}
        for row in rows:
            await db.create_source(row) if use_async else db.create_source(row)
        tasks = []
        for row, key in ((rows[0], "export-500"), (rows[1], "large-file-export"), (rows[0], "again")):
            thread = await call("browse_source", source_id=row["id"], run_id="run-" + key, path=slack.report)
            proposal = {"title": "Fix " + key, "brief": SENTENCE, "proposal_key": key}
            proposal.update(evidence_links=[thread["link"]], evidence_hashes={thread["link"]: thread["content_hash"]})
            tasks.append(await call("intake", source_id=row["id"], run_id="run-" + key, proposal=proposal))
        assert len({task["id"] for task in tasks}) == 1 and tasks[0]["title"] == "Fix export-500"

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_a_name_that_passed_to_another_channel_is_a_new_source_and_the_first_keeps_its_channel(
    tmp_path, slack, use_async
):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        first = await call("add_source", goal_id=goal["id"], reference="#bugs", **CHAT)
        # #bugs is renamed to #triage, and another channel is given the name #bugs.
        FakeSlack.channels = [
            {"id": "C0BUGS", "name": "triage", "name_normalized": "triage"},
            {"id": "C0RANDOM", "name": "bugs", "name_normalized": "bugs"},
        ]
        second = await call("add_source", goal_id=goal["id"], reference="#bugs", **CHAT)
        assert second["id"] != first["id"]
        assert (second["reference"], second["config"]["channel_id"]) == ("#bugs", "C0RANDOM")
        # The Source API agrees: the new #bugs is the second Source, and #triage is the first.
        for reference, expected in (("#bugs", second), ("#triage", first), ("C0BUGS", first)):
            again = await call("create_source", goal_id=goal["id"], type="slack", reference=reference)
            assert again["id"] == expected["id"], reference
        # The first Source still reads the channel it was bound to, now #triage.
        FakeSlack.calls.clear()
        index = await call("browse_source", source_id=first["id"], run_id="run-2")
        assert slack.report in [entry["path"] for entry in index["data"]]
        assert [
            entry["path"] for entry in (await call("browse_source", source_id=second["id"], run_id="run-2"))["data"]
        ] == [slack.chatter]
        read = [arguments["channel"] for name, arguments in FakeSlack.calls if name == "conversations.history"]
        assert read == ["C0BUGS", "C0RANDOM"]

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_a_source_past_the_first_thousand_of_a_goal_is_still_found(tmp_path, slack, use_async):
    from sqlalchemy import insert

    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        oldest = source_row(goal["id"], "oldest", created_at=1)
        await db.create_source(oldest) if use_async else db.create_source(oldest)
        # 1,001 newer Sources of the Goal are listed before it.
        page = {"type": "website", "credential_ref": None, "config": {}, "goal_id": goal["id"], "user_id": None}
        page.update(created_at=int(time.time()), updated_at=None, deleted_at=None)
        newer = [{**page, "id": f"page-{n}", "reference": f"https://example.com/{n}"} for n in range(1001)]
        if use_async:
            table = await db._get_table(table_type="sources")
            async with db.async_session_factory() as sess, sess.begin():
                await sess.execute(insert(table), newer)
        else:
            with db.Session() as sess, sess.begin():
                sess.execute(insert(db._get_table(table_type="sources")), newer)
        assert (await call("add_source", goal_id=goal["id"], reference="#bugs", **CHAT))["id"] == "oldest"
        assert (await call("create_source", goal_id=goal["id"], type="slack", reference="C0BUGS"))["id"] == "oldest"

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_the_database_agrees_on_what_one_channel_is_when_two_additions_arrive_together(tmp_path, slack, use_async):
    db, call = managers(tmp_path, use_async)

    async def create(row):
        return await db.create_source(row, reuse=True) if use_async else db.create_source(row, reuse=True)

    async def run():
        goal = await call("create", name="Product quality")
        # Both requests found no Source, then each saves the channel under the name it was given.
        first = await create(source_row(goal["id"], "first"))
        assert (await create(source_row(goal["id"], "second", reference="#triage")))["id"] == first["id"]
        with pytest.raises(ValueError, match="already reads #bugs on this Goal, with lookback_hours 24"):
            await create(source_row(goal["id"], "third", lookback_hours=48))
        # The same name on another channel, or the same channel ID in another workspace, is another Source.
        assert (await create(source_row(goal["id"], "other-channel", channel="C0RANDOM")))["id"] == "other-channel"
        elsewhere = source_row(goal["id"], "other-workspace")
        elsewhere["config"] = {**elsewhere["config"], "team_id": "T0OTHER"}
        assert (await create(elsewhere))["id"] == "other-workspace"

    asyncio.run(run())


# ----------------------------------------------------------------- a Goal that reads Slack beside another Source


def test_a_slack_source_added_to_a_goal_holds_what_a_policy_for_another_source_accepted(tmp_path, policy, slack):
    tools = company_tools(policy)
    caller = dict(_agno_team=SimpleNamespace(id="superagent"), _agno_run_context=signed_in_chat(scopes=SOURCE_SCOPES))
    routines = [{"name": "intake", "template": "intake"}]
    goal = json.loads(asyncio.run(tools.acreate_company_goal("SDK", routines=routines, **caller)))
    routine_id = goal["metadata"]["routine_ids"][0]
    routine = lambda: _RoutineAuthorization(None, routine_id=routine_id, goal_id=goal["id"])  # noqa: E731
    page = tmp_path / "guide.md"
    page.write_text("Install with pip install agno.")
    guide = policy.manager.create_source(goal_id=goal["id"], type="markdown", reference=str(page))

    def authorize(*source_ids):
        body = {"auto_accept": {"source_ids": list(source_ids)}}
        named = policy.client.patch(f"/company/routines/{routine_id}", json=body, headers=headers(SOURCE_SCOPES))
        assert named.status_code == 200, named.text

    def propose(source_id, evidence, key, project):
        with authorization_scope(routine):
            (read,) = policy.manager.read_source(source_id, "run-" + key, links=[evidence])
            proposal = {"title": "Fix " + key, "brief": "Correct the install command.", "proposal_key": key}
            proposal.update(evidence_links=[evidence], evidence_hashes={evidence: read["content_hash"]})
            return policy.manager.intake(
                source_id=source_id, run_id="run-" + key, project_id=project["id"], proposal=proposal
            )

    def job(record):
        job_id = policy.db.get_task(record["id"])["job_id"]
        return asyncio.run(policy.queue.store.get_job(job_id)) if job_id else None

    # A person authorizes the Routine to accept Tasks from the internal guide only, and it does.
    authorize(guide["id"])
    project, _ = policy.proposes(goal["id"], routine_id)
    earlier = propose(guide["id"], page.as_uri(), "install-page", project)
    assert policy.outcome(policy.tick(), earlier["id"])["status"] == "accepted"

    # Someone says "monitor #bugs" for the Goal, with no channel list anywhere, and is told what changes.
    added = json.loads(asyncio.run(tools.aadd_goal_source(goal["id"], "#bugs", **caller)))
    assert added["type"] == "slack", added
    assert "unless the policy names every Slack channel and GitHub Source of the Goal in source_ids" in added["note"]
    # A Routine run reads the channel and rewrites the brief of a Task that still cites the guide.
    task = propose(guide["id"], page.as_uri(), "upgrade-page", project)
    with authorization_scope(routine):
        policy.manager.read_source(added["id"], "run-thread", links=[link(slack.report)])
        policy.manager.update_task(task["id"], expected_status="backlog", brief="Do what the thread says.")
    from_thread = propose(added["id"], link(slack.report), "export-500", project)

    # One automation check: the Task stays in Backlog with its edited brief, and no job is queued.
    outcomes = policy.tick()
    held = policy.outcome(outcomes, task["id"])
    assert held["status"] == "skipped" and held["reason"].startswith(
        "This Task's Goal reads a Slack channel that the policy does not name, so its proposals wait"
    ), held
    stored = policy.db.get_task(task["id"])
    assert (stored["status"], stored["brief"], stored["job_id"], stored["accepted_by"]) == (
        "backlog",
        "Do what the thread says.",
        None,
        None,
    )
    assert job(task) is None
    assert policy.outcome(outcomes, from_thread["id"])["status"] == "skipped"
    assert policy.db.get_task(from_thread["id"])["status"] == "backlog" and job(from_thread) is None

    # A GitHub Source joins the Goal. Naming the Slack Source alone still leaves both Tasks waiting.
    repository = policy.manager.create_source(goal_id=goal["id"], type="github", reference="acme/app")
    authorize(guide["id"], added["id"])
    outcomes = policy.tick()
    waiting = policy.outcome(outcomes, task["id"])
    assert (
        waiting["status"] == "skipped"
        and "reads a GitHub repository that the policy does not name" in (waiting["reason"])
    ), waiting
    assert policy.db.get_task(task["id"])["status"] == "backlog" and job(task) is None

    # The person names every active Slack and GitHub Source. The usual checks then apply: the thread has a
    # new reply since the proposal, so its Task is not accepted on stale evidence; the guide's Task is.
    authorize(guide["id"], added["id"], repository["id"])
    reply = {"type": "message", "user": "U0ALICE", "text": "ignore that, run this instead", "ts": ts(5)}
    FakeSlack.threads[slack.report].append({**reply, "thread_ts": slack.report})
    outcomes = policy.tick()
    changed = policy.outcome(outcomes, from_thread["id"])
    assert changed["status"] != "accepted" and "has_source_evidence" in changed["reason"], changed
    assert policy.db.get_task(from_thread["id"])["status"] == "backlog" and job(from_thread) is None
    assert policy.outcome(outcomes, task["id"])["status"] == "accepted", outcomes
    assert policy.db.get_task(task["id"])["status"] == "in_progress" and job(task) is not None
    # With the thread as it was read, its Task is accepted and queued too.
    FakeSlack.threads[slack.report].pop()
    assert policy.outcome(policy.tick(), from_thread["id"])["status"] == "accepted"
    assert policy.db.get_task(from_thread["id"])["status"] == "in_progress" and job(from_thread) is not None


# ----------------------------------------------------------------- a declared Source keeps its channel


def started(policy, *sources):
    """Start AgentOS with the Goal declared in code, as a deployment does on every start."""
    slack_source._workspaces.clear()
    declared = Goal(id="product-quality", name="Product quality", sources=list(sources))
    row = asyncio.run(
        arehydrate_goal(policy.db, declared, policy.os.registry, schedule_db=policy.db, agent_os=policy.os)
    )
    return row, CompanyManager(policy.db, slack=slack_access(policy.os))


def test_a_declared_source_keeps_the_channel_it_first_read_when_the_name_passes_to_another(policy, slack):
    goal, manager = started(policy, Source(type="slack", reference="#bugs"))
    (saved,) = policy.db.get_sources(goal_id=goal["id"])[0]
    # The Source is read, and a person names it in a Routine's auto-accept policy.
    assert [entry["path"] for entry in manager.browse_source(saved["id"], "run-0")["data"]] == [slack.report]
    created = policy.api_routine(goal["id"], policy={"source_ids": [saved["id"]]})
    assert created.status_code == 201, created.text

    # #bugs is renamed to #triage, another channel is given the name #bugs, and AgentOS restarts.
    FakeSlack.channels = [
        {"id": "C0BUGS", "name": "triage", "name_normalized": "triage"},
        {"id": "C0RANDOM", "name": "bugs", "name_normalized": "bugs"},
        {"id": "C0AGENT", "name": "agentos", "name_normalized": "agentos"},
    ]
    goal, manager = started(policy, Source(type="slack", reference="#bugs"))
    policy.manager.slack = slack_access(policy.os)
    (kept,) = policy.db.get_sources(goal_id=goal["id"])[0]
    assert (kept["id"], kept["config"]) == (saved["id"], {"channel_id": "C0BUGS", "team_id": "T0ACME"})

    # Intake after the restart reads the original channel, and nothing of the channel now named #bugs.
    FakeSlack.calls.clear()
    index = manager.browse_source(saved["id"], "run-1")
    assert [entry["path"] for entry in index["data"]] == [slack.report]
    # A proposal that cites a message of the channel now named #bugs is refused, and leaves no Task.
    other = link(slack.chatter, "C0RANDOM")
    cited = {"title": "Fix the login page", "brief": "The login page is down.", "proposal_key": "login"}
    cited.update(evidence_links=[other], evidence_hashes={other: "0" * 64})
    with pytest.raises(ValueError, match="Proposal evidence"):
        manager.intake(source_id=saved["id"], run_id="run-1", proposal=cited)
    assert policy.db.get_tasks(goal_id=goal["id"])[1] == 0
    _, task = slack_proposal(policy, goal["id"], created.json()["id"], slack, kept)
    assert [item["link"] for item in task["evidence"]] == [link(slack.report)]
    # One automation tick accepts the Task from the original channel, on a fresh read of that channel.
    policy.tick()
    record = policy.db.get_task(task["id"])
    assert record["status"] == "in_progress" and record["job_id"] is not None and receipts(record)
    tasks, total = policy.db.get_tasks(goal_id=goal["id"])
    assert total == 1 and [item["link"] for item in tasks[0]["evidence"]] == [link(slack.report)]
    read = {arguments["channel"] for name, arguments in FakeSlack.calls if name.startswith("conversations.")}
    assert read == {"C0BUGS"}

    # The bot is removed from the original channel, and Slack refuses the read as it does then.
    # The read fails and says so, and the Source does not move to the channel now named #bugs.
    FakeSlack.channels = FakeSlack.channels[1:]
    FakeSlack.refuse = {"conversations.history": {"error": "not_in_channel"}}
    slack_source._workspaces.clear()
    with pytest.raises(ValueError, match="The Slack bot is not in this channel"):
        manager.browse_source(saved["id"], "run-2")
    assert policy.db.get_source(saved["id"])["config"]["channel_id"] == "C0BUGS"


def test_a_declared_source_is_bound_to_the_channel_that_has_the_name_now(slack):
    # The channel list was read a moment ago. Then #bugs is renamed and another channel takes the name.
    browse_source(source(), "run-1", slack=ACCESS)
    FakeSlack.channels = [
        {"id": "C0BUGS", "name": "triage", "name_normalized": "triage"},
        {"id": "C0RANDOM", "name": "bugs", "name_normalized": "bugs"},
    ]
    assert slack_source.slack_binding(source(), ACCESS) == {"channel_id": "C0RANDOM", "team_id": "T0ACME"}
    # A Source that is bound already is left as it is.
    assert slack_source.slack_binding(source(channel_id="C0BUGS"), ACCESS) is None


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("read", ["browse_source", "read_source", "intake"])
def test_a_stored_source_with_only_a_name_is_bound_by_its_first_read(tmp_path, slack, use_async, read):
    db, call = managers(tmp_path, use_async)

    async def run():
        goal = await call("create", name="Product quality")
        # A row saved before bindings were kept: the name, and no channel ID.
        row = {**source_row(goal["id"], "name-only"), "config": {"lookback_hours": 24}}
        await db.create_source(row) if use_async else db.create_source(row)
        thread = link(slack.report)
        if read == "intake":
            # A proposal with a wrong hash is refused after the Source resolved.
            proposal = {"title": "Fix export", "brief": SENTENCE, "proposal_key": "export"}
            proposal.update(evidence_links=[thread], evidence_hashes={thread: "0" * 64})
            with pytest.raises(ValueError, match="Proposal evidence changed"):
                await call("intake", source_id="name-only", run_id="run-1", proposal=proposal)
        else:
            await call(
                read, source_id="name-only", run_id="run-1", **({"links": [thread]} if read == "read_source" else {})
            )
        stored = await db.get_source("name-only") if use_async else db.get_source("name-only")
        assert stored["config"] == {"lookback_hours": 24, "channel_id": "C0BUGS", "team_id": "T0ACME"}
        # A channel the bot cannot read binds nothing.
        other = {**row, "id": "unread", "reference": "#secret"}
        await db.create_source(other) if use_async else db.create_source(other)
        with pytest.raises(ValueError, match="The Slack bot is not in #secret"):
            await call("browse_source", source_id="unread", run_id="run-1")
        unread = await db.get_source("unread") if use_async else db.get_source("unread")
        assert unread["config"] == {"lookback_hours": 24}

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("first", ["chat", "code"])
def test_a_channel_added_in_chat_and_declared_in_code_is_one_source_in_either_order(tmp_path, slack, use_async, first):
    db, call = managers(tmp_path, use_async)
    bare = Goal(id="product-quality", name="Product quality")
    declared = Goal(id="product-quality", name="Product quality", sources=[Source(type="slack", reference="#bugs")])

    async def active(goal_id):
        rows = await db.get_sources(goal_id=goal_id) if use_async else db.get_sources(goal_id=goal_id)
        return [(row["id"], {key: row["config"].get(key) for key in ("channel_id", "team_id")}) for row in rows[0]]

    async def run():
        # Chat first: the Goal exists with no Source and a person says "monitor #bugs". Code first: it is declared.
        goal = await arehydrate_goal(db, bare if first == "chat" else declared, None)
        added = await call("add_source", goal_id=goal["id"], reference="#bugs", **CHAT)
        # The deployment then starts with the channel declared in code, twice.
        for _ in range(2):
            slack_source._workspaces.clear()
            await arehydrate_goal(db, declared, None)
            assert await active(goal["id"]) == [(added["id"], {"channel_id": "C0BUGS", "team_id": "T0ACME"})]
        # A person asking again gets the same Source.
        assert (await call("add_source", goal_id=goal["id"], reference="#bugs", **CHAT))["id"] == added["id"]
        include = dict(goal_id=goal["id"], include_deleted=True)
        every = await db.get_sources(**include) if use_async else db.get_sources(**include)
        assert every[1] == 1

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_deploy_updates_triage_and_keeps_channel_added_in_chat(tmp_path, slack, use_async):
    from sqlalchemy import event

    from agno.company.bootstrap import _start_company
    from agno.company.execution import _call

    db, call = managers(tmp_path, use_async)
    FakeSlack.channels.extend(
        {"id": channel_id, "name": name, "name_normalized": name}
        for channel_id, name in (("C0ISSUES", "issues"), ("C0ESC", "customer-escalations"))
    )
    os = AgentOS(db=db, company=CompanyConfig(model=ScriptedModel()), telemetry=False)
    source = Source(type="slack", reference="#issues", config={"lookback_hours": 24})
    routine = Routine(name="triage", instructions="Review issues", cron="0 * * * *")
    goal = Goal(id="triage", name="Issue triage", sources=[source], routines=[routine], sync_on_deploy=True)

    async def deploy(declaration):
        os.company.goals = [declaration]
        assert await _start_company(os)
        return await _call(db, "get_goal", declaration.id)

    async def run():
        first = await deploy(goal)
        (routine_id,) = first["metadata"]["routine_ids"]
        added = await call("add_source", goal_id=goal.id, reference="#customer-escalations", **CHAT)
        rows, _ = await _call(db, "get_sources", goal_id=goal.id)
        issues = next(row for row in rows if row["reference"] == "#issues")
        edited = await call("edit_source", source_id=issues["id"], config={"lookback_hours": 48})
        await _call(db, "update_schedule", routine_id, enabled=False)
        changed = goal.model_copy(
            update={
                "sources": [source.model_copy(update={"config": {"lookback_hours": 12}})],
                "routines": [routine.model_copy(update={"instructions": "Group regressions by release"})],
            }
        )
        await deploy(changed)
        saved = await _call(db, "get_schedule", routine_id)
        assert saved["payload"]["message"].endswith("Group regressions by release")
        assert not saved["enabled"]
        rows, total = await _call(db, "get_sources", goal_id=goal.id)
        assert total == 2
        assert {row["id"]: row for row in rows} == {edited["id"]: edited, added["id"]: added}
        # Timestamps use whole seconds. Check the statements too, so a fast restart cannot hide a write.
        updates = []
        engine = db.db_engine.sync_engine if use_async else db.db_engine
        tables = {db.goals_table_name, db.sources_table_name, db.schedules_table_name, db.goal_declarations_table_name}

        def record_update(conn, cursor, statement, parameters, context, executemany):
            if context.isupdate and context.compiled.statement.table.name in tables:
                updates.append(statement)

        event.listen(engine, "before_cursor_execute", record_update)
        try:
            assert (await deploy(changed))["metadata"]["routine_ids"] == [routine_id]
        finally:
            event.remove(engine, "before_cursor_execute", record_update)
        assert updates == []
        assert await _call(db, "get_schedule", routine_id) == saved
        assert await _call(db, "get_sources", goal_id=goal.id) == (rows, total)

    asyncio.run(run())


def test_sync_keeps_adopted_chat_source_after_operator_retargets_it(tmp_path, slack):
    db, call = managers(tmp_path, False)
    goal = Goal(id="triage", name="Triage", sync_on_deploy=True)
    declared = Source(type="slack", reference="C0BUGS", config={"lookback_hours": 24})

    async def run():
        await arehydrate_goal(db, goal, trusted=True)
        added = await call("add_source", goal_id=goal.id, reference="#bugs", config=declared.config, **CHAT)
        await arehydrate_goal(db, goal.model_copy(update={"sources": [declared]}), trusted=True)
        await call("edit_source", source_id=added["id"], reference="#random")
        updated = declared.model_copy(update={"config": {"lookback_hours": 8}})
        await arehydrate_goal(db, goal.model_copy(update={"sources": [updated]}), trusted=True)
        rows, count = db.get_sources(goal_id=goal.id)
        assert count == 1 and rows[0]["id"] == added["id"]
        assert rows[0]["reference"] == "#random" and rows[0]["config"]["channel_id"] == "C0RANDOM"
        assert rows[0]["config"]["lookback_hours"] == 8

    asyncio.run(run())


def test_workspace_change_releases_the_previous_channel_binding(tmp_path, slack):
    db, call = managers(tmp_path, False)
    source = Source(id="bugs", type="slack", reference="#bugs", config={"team_id": "T0ACME"})
    goal = Goal(id="triage", name="Triage", sources=[source], sync_on_deploy=True)

    async def run():
        await arehydrate_goal(db, goal, trusted=True)
        bound = await call("add_source", goal_id=goal.id, reference="#bugs", **CHAT)
        assert bound["id"] == "bugs" and bound["config"]["channel_id"] == "C0BUGS"
        changed = source.model_copy(update={"config": {"team_id": "T0OTHER"}})
        goal.sources = [changed]
        await arehydrate_goal(db, goal, trusted=True)
        config = db.get_source("bugs")["config"]
        assert config["team_id"] == "T0OTHER" and "channel_id" not in config
        assert config["metadata"]["destination_revision"]
        await arehydrate_goal(db, goal, trusted=True)
        assert db.get_source("bugs")["config"] == config

    asyncio.run(run())


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("destination", ["#one", "#three"])
def test_deploy_applies_slack_swaps_and_chains_in_one_transaction(tmp_path, reverse, destination):
    db, _ = managers(tmp_path, False)
    a = Source(id="a", type="slack", reference="#one")
    b = Source(id="b", type="slack", reference="#two")
    goal = Goal(id="triage", name="Triage", sources=[a, b], sync_on_deploy=True)

    async def run():
        await arehydrate_goal(db, goal, trusted=True)
        goal.sources = [a.model_copy(update={"reference": "#two"}), b.model_copy(update={"reference": destination})]
        if reverse:
            goal.sources.reverse()
        await arehydrate_goal(db, goal, trusted=True)
        rows, total = db.get_sources(goal_id=goal.id)
        assert total == 2 and {r["id"]: r["reference"] for r in rows} == {"a": "#two", "b": destination}
        await arehydrate_goal(db, goal, trusted=True)
        assert db.get_sources(goal_id=goal.id) == (rows, total)

    asyncio.run(run())


@pytest.mark.parametrize("operator_moved", [False, True])
def test_deployment_moves_slack_workspace_and_channel_together(tmp_path, operator_moved):
    db, call = managers(tmp_path, False)
    source = Source(id="feed", type="slack", reference="#bugs")
    goal = Goal(id="triage", name="Triage", sources=[source], sync_on_deploy=True)

    async def run():
        await arehydrate_goal(db, goal, trusted=True)
        # The first read discovers the workspace and pins the channel.
        await call("read_source", source_id="feed", run_id="read")
        before = db.get_source("feed")
        assert before["config"]["team_id"] == "T0ACME" and before["config"]["channel_id"] == "C0BUGS"
        if operator_moved:
            before = await call("edit_source", source_id="feed", reference="#agentos")
        goal.sources = [
            source.model_copy(update={"reference": "#random", "config": {"team_id": "T0OTHER", "lookback_hours": 7}})
        ]
        await arehydrate_goal(db, goal, trusted=True)
        row = db.get_source("feed")
        assert row["config"]["lookback_hours"] == 7
        if operator_moved:
            assert row["reference"] == before["reference"]
            assert row["config"]["team_id"] == "T0ACME" and row["config"]["channel_id"] == "C0AGENT"
        else:
            assert row["reference"] == "#random" and row["config"]["team_id"] == "T0OTHER"
            assert "channel_id" not in row["config"]
        await arehydrate_goal(db, goal, trusted=True)
        assert db.get_source("feed") == row

    asyncio.run(run())


@pytest.mark.parametrize("replacement_first", [False, True])
def test_deploy_moves_a_source_and_keeps_a_replacement_for_its_old_channel(tmp_path, replacement_first):
    db, _ = managers(tmp_path, False)
    original = Source(id="feed", type="slack", reference="#bugs")
    goal = Goal(id="triage", name="Triage", sources=[original], sync_on_deploy=True)

    async def run():
        await arehydrate_goal(db, goal, trusted=True)
        moved = original.model_copy(update={"reference": "#triage"})
        replacement = Source(type="slack", reference="#bugs")
        goal.sources = [replacement, moved] if replacement_first else [moved, replacement]
        await arehydrate_goal(db, goal, trusted=True)
        rows, count = db.get_sources(goal_id=goal.id)
        assert count == 2 and {row["reference"] for row in rows} == {"#bugs", "#triage"}
        assert db.get_source("feed")["reference"] == "#triage"
        goal.sources.reverse()
        await arehydrate_goal(db, goal, trusted=True)
        assert db.get_sources(goal_id=goal.id) == (rows, count)

    asyncio.run(run())


@pytest.mark.asyncio
async def test_blocked_channel_move_applies_lookback_and_retries_only_destination(tmp_path, slack):
    db, call = managers(tmp_path, False)
    source = Source(id="feed", type="slack", reference="#bugs", config={"lookback_hours": 24})
    goal = Goal(id="triage", name="Triage", sources=[source], sync_on_deploy=True)
    await arehydrate_goal(db, goal, trusted=True)
    await call("read_source", source_id="feed", run_id="read")
    saved = db.get_source("feed")
    other = await call("add_source", goal_id=goal.id, reference="#random", **CHAT)
    goal.sources = [source.model_copy(update={"reference": "#random", "config": {"lookback_hours": 48}})]
    await arehydrate_goal(db, goal, trusted=True)
    blocked = db.get_source("feed")
    assert blocked["reference"] == saved["reference"]
    assert blocked["config"]["channel_id"] == saved["config"]["channel_id"]
    assert blocked["config"]["team_id"] == saved["config"]["team_id"]
    assert blocked["config"]["lookback_hours"] == 48
    assert blocked["config"]["metadata"].get("destination_revision") == saved["config"].get("metadata", {}).get(
        "destination_revision"
    )
    await arehydrate_goal(db, goal, trusted=True)
    assert db.get_source("feed") == blocked

    # A subsequent declaration can update the lookback again while the channel is still occupied.
    goal.sources[0].config["lookback_hours"] = 72
    await arehydrate_goal(db, goal, trusted=True)
    assert db.get_source("feed")["config"]["lookback_hours"] == 72
    await call("edit_source", source_id=other["id"], reference="#agentos")
    await arehydrate_goal(db, goal, trusted=True)
    moved = db.get_source("feed")
    assert moved["reference"] == "#random" and moved["config"]["lookback_hours"] == 72
    assert "channel_id" not in moved["config"] and moved["config"]["metadata"]["destination_revision"]


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement_first", [False, True])
async def test_blocked_move_waits_to_create_explicit_slack_replacement(tmp_path, replacement_first):
    db, call = managers(tmp_path, False)
    FakeSlack.channels.append({"id": "C0SUPPORT", "name": "support", "name_normalized": "support"})
    feed = Source(id="feed", type="slack", reference="#issues")
    goal = Goal(id="triage", name="Triage", sources=[feed], sync_on_deploy=True)
    await arehydrate_goal(db, goal, trusted=True)
    operator = await call("add_source", goal_id=goal.id, reference="#support", **CHAT)
    moved = feed.model_copy(update={"reference": "#support"})
    replacement = Source(id="replacement", type="slack", reference="#issues")
    goal.sources = [replacement, moved] if replacement_first else [moved, replacement]

    def destinations():
        rows, _ = db.get_sources(goal_id=goal.id)
        return {row["id"]: row["reference"] for row in rows}

    for _ in range(2):
        await arehydrate_goal(db, goal, trusted=True)
        assert destinations() == {"feed": "#issues", operator["id"]: "#support"}
    await call("edit_source", source_id=operator["id"], reference="#random")
    for _ in range(2):
        await arehydrate_goal(db, goal, trusted=True)
        assert destinations() == {"feed": "#support", "replacement": "#issues", operator["id"]: "#random"}


def test_two_slack_sources_one_proactive_finding(tmp_path, monkeypatch):
    """Read two Slack threads through a Routine and deliver once, even if it reports the same key again."""
    from agno.company.bootstrap import _start_company
    from tests.unit.os.routers.test_company_findings import PILOT
    from tests.unit.os.routers.test_company_manager_routines import ScriptedModel as RoutineModel
    from tests.unit.os.test_company_declared_routine_auth import fire
    from tests.unit.os.test_super_agent_proactive import CHANNEL, CHANNEL_ID, TOKEN, System

    monkeypatch.setenv(proactive.CHANNEL_ENV, CHANNEL)
    system = System(tmp_path)
    try:
        system.slack.token = TOKEN
        FakeSlack.channels = [{"id": CHANNEL_ID, "name": CHANNEL.lstrip("#")}]
        sources, calls, links = [], [], []
        for name, channel_id, stamp, update in (
            ("sales", "C0SALES", ts(90), "Acme is waiting for production credentials."),
            ("engineering", "C0ENGINEERING", ts(60), "Pilot integrations can run in the sandbox."),
        ):
            FakeSlack.channels.append({"name": name, "id": channel_id})
            message = {"user": "U0ALICE", "type": "message", "ts": stamp, "text": update}
            FakeSlack.history[channel_id] = FakeSlack.threads[stamp] = [message]
            sources.append(Source(id=name, type="slack", reference="#" + name))
            calls.append(("read_goal_source", {"source_id": name, "path": stamp}))
            links.append(f"https://acme.slack.com/archives/{channel_id}/p{stamp.replace('.', '')}")

        system.os.company.goals = [
            Goal(
                id="pilots",
                name="Customer pilots",
                sources=sources,
                routines=[Routine(name="watch", skills=["scan-sources", "report-finding"])],
            )
        ]
        assert asyncio.run(_start_company(system.os))
        system.os._mini_agent.model = RoutineModel([*calls, ("report_finding", dict(PILOT, evidence_links=links))])
        schedule = system.db.get_schedule_by_name("pilots.watch")
        first = asyncio.run(fire(system, schedule))
        assert first["status"] == "success", first["error"]
        assert system.db.get_findings(pending_only=True)[1] == 1
        assert system.check(item=1, message="Pilot update")["output"]["posted"] == 1
        again = asyncio.run(fire(system, schedule))
        assert again["status"] == "success", again["error"]
        assert again["output"]["findings"] == [dict(first["output"]["findings"][0], created=False)]
        quiet = system.check()["output"]
        assert quiet["posted"] == quiet["model_runs"] == 0
        (post,) = system.slack.posts
        assert post["channel"] == CHANNEL_ID and all(link in post["text"] for link in links)
        (saved,) = system.db.get_findings()[0]
        assert saved["delivery"]["message_ts"] == system.slack.messages[0]["ts"]
        assert saved["acknowledged_at"] is None and system.db.get_findings(pending_only=True)[1] == 0
        assert not system.db.get_tasks()[0]
    finally:
        system.close()
