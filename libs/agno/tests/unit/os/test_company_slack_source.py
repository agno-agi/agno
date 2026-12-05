"""A Slack channel as a Goal Source: recent threads, one document each, read with the Slack interface's token."""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from slack_sdk.errors import SlackApiError

from agno.agent import Agent
from agno.company import AsyncCompanyManager, CompanyManager, Source, slack_source
from agno.company.declarations import AutoAccept
from agno.company.routines import _RoutineAuthorization
from agno.company.sources import browse_source, read_source
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.run import RunContext
from agno.run.authorization import authorization_scope
from agno.tools.company import CompanyTools
from tests.unit.os.test_company_policy_path import PolicySystem, receipts

BOT_USER, BOT_ID = "U0BOT", "B0BOT"
SENTENCE = "the export button returns a 500 on large files"
INTERFACES = [SimpleNamespace(type="slack", token="xoxb-test", ssl=None)]


def ts(seconds_ago, micro=100):
    return f"{int(time.time() - seconds_ago)}.{micro:06d}"


class FakeSlack:
    """The Slack Web API methods the reader calls, answering from lists a test fills in."""

    channels = [{"id": "C0BUGS", "name": "bugs", "name_normalized": "bugs"}]
    history: list = []
    threads: dict = {}
    refuse: dict = {}
    calls: list = []

    def __init__(self, token=None, ssl=None):
        self.token = token
        self.retry_handlers = []

    def _answer(self, method, payload, **arguments):
        FakeSlack.calls.append((method, arguments))
        if method in FakeSlack.refuse:
            raise SlackApiError(method, {"ok": False, **FakeSlack.refuse[method]})
        return payload

    def auth_test(self):
        identity = {"url": "https://acme.slack.com/", "user_id": BOT_USER, "bot_id": BOT_ID}
        return self._answer("auth.test", identity)

    def users_conversations(self, **arguments):
        return self._answer("users.conversations", {"channels": FakeSlack.channels}, **arguments)

    def conversations_history(self, **arguments):
        recent = [message for message in FakeSlack.history if float(message["ts"]) >= float(arguments["oldest"])]
        return self._answer("conversations.history", {"messages": recent, "has_more": False}, **arguments)

    def conversations_replies(self, **arguments):
        if arguments["ts"] not in FakeSlack.threads:
            FakeSlack.calls.append(("conversations.replies", arguments))
            raise SlackApiError("conversations.replies", {"ok": False, "error": "thread_not_found"})
        return self._answer("conversations.replies", {"messages": FakeSlack.threads[arguments["ts"]]}, **arguments)

    def users_info(self, user):
        return self._answer("users.info", {"user": {"profile": {"display_name": {"U0ALICE": "alice"}.get(user)}}})


@pytest.fixture(autouse=True)
def slack(monkeypatch):
    """A channel #bugs with one report in a thread, a bot post, a join event and an old message."""
    import slack_sdk

    report, bot_post, old = ts(600), ts(300), ts(3 * 86400)
    parent = {"type": "message", "user": "U0ALICE", "text": SENTENCE, "ts": report, "thread_ts": report}
    parent["reply_count"] = 2
    FakeSlack.history = [
        {"type": "message", "subtype": "channel_join", "user": "U0NEW", "text": "joined", "ts": ts(100)},
        {"type": "message", "user": "U0BOB", "text": "also sent to channel", "ts": ts(200), "thread_ts": report},
        {"type": "message", "bot_id": BOT_ID, "text": "I can fix the export bug. Accept?", "ts": bot_post},
        parent,
        {"type": "message", "user": "U0ALICE", "text": "an old report", "ts": old},
    ]
    FakeSlack.threads = {
        report: [
            parent,
            {"type": "message", "user": "U0BOB", "text": "same here &amp; on CSV", "ts": ts(500), "thread_ts": report},
            {"type": "message", "user": BOT_USER, "text": "Looking into it.", "ts": ts(400), "thread_ts": report},
        ],
        bot_post: [{"type": "message", "bot_id": BOT_ID, "text": "I can fix the export bug. Accept?", "ts": bot_post}],
        old: [{"type": "message", "user": "U0ALICE", "text": "an old report", "ts": old}],
    }
    FakeSlack.refuse, FakeSlack.calls = {}, []
    monkeypatch.setattr(slack_sdk, "WebClient", FakeSlack)
    slack_source._workspaces.clear()
    yield SimpleNamespace(report=report, bot_post=bot_post, old=old)
    slack_source._workspaces.clear()


def source(**config):
    return {"id": "source-1", "type": "slack", "reference": "#bugs", "credential_ref": None, "config": config}


def link(thread):
    return f"https://acme.slack.com/archives/C0BUGS/p{thread.replace('.', '')}"


# ----------------------------------------------------------------- the declaration


def test_a_slack_source_is_a_channel_name_and_a_number_of_hours():
    assert Source(type="slack", reference="#bugs").config == {}
    assert Source(type="slack", reference="#bugs", config={"lookback_hours": 48}).config == {"lookback_hours": 48}
    for reference in ("bugs", "C0BUGS", "#two words", "https://acme.slack.com/archives/C0BUGS"):
        with pytest.raises(ValueError, match="channel name such as #bugs"):
            Source(type="slack", reference=reference)
    for hours in (0, 169, True, "24", 1.5):
        with pytest.raises(ValueError, match="lookback_hours must be a whole number"):
            Source(type="slack", reference="#bugs", config={"lookback_hours": hours})
    with pytest.raises(ValueError, match="lookback_hours only"):
        Source(type="slack", reference="#bugs", config={"paths": ["a.md"]})
    with pytest.raises(ValueError, match="leave credential_ref out"):
        Source(type="slack", reference="#bugs", credential_ref="SLACK_TOKEN")


# ----------------------------------------------------------------- reading


def test_the_index_lists_threads_people_started_in_the_window(slack):
    page = browse_source(source(), "run-1", interfaces=INTERFACES)
    # The bot's own post, the join event, the reply sent to the channel and the old message are left out.
    assert page["data"] == [{"path": slack.report, "link": link(slack.report)}]
    assert page["total_count"] == 1 and page["next_offset"] is None
    listed = next(arguments for method, arguments in FakeSlack.calls if method == "users.conversations")
    assert listed["types"] == "public_channel,private_channel"
    history = next(arguments for method, arguments in FakeSlack.calls if method == "conversations.history")
    assert history["channel"] == "C0BUGS"
    assert 86400 - 5 < time.time() - float(history["oldest"]) < 86400 + 5
    # A longer window reaches the older message.
    wider = browse_source(source(lookback_hours=96), "run-1", interfaces=INTERFACES)
    assert [entry["path"] for entry in wider["data"]] == [slack.report, slack.old]


def test_a_thread_is_one_document_without_the_bots_own_replies(slack):
    read = browse_source(source(), "run-1", path=slack.report, interfaces=INTERFACES)
    lines = read["content"].split("\n")
    assert lines[0] == "Slack thread in #bugs"
    assert lines[1].endswith(f"alice: {SENTENCE}") and lines[2].endswith("U0BOB: same here & on CSV")
    assert len(lines) == 3 and "Looking into it" not in read["content"]
    assert read["link"] == link(slack.report) and read["source_id"] == "source-1" and read["run_id"] == "run-1"
    # The evidence link reads the same thread again, with the same hash.
    (again,) = read_source(source(), "run-2", links=[link(slack.report)], interfaces=INTERFACES)
    assert again["content_hash"] == read["content_hash"] and again["link"] == read["link"]
    # A new reply changes the hash, so a proposal made from the earlier read is refused.
    FakeSlack.threads[slack.report].append({"type": "message", "user": "U0BOB", "text": "fixed?", "ts": ts(10)})
    (changed,) = read_source(source(), "run-3", links=[link(slack.report)], interfaces=INTERFACES)
    assert changed["content_hash"] != read["content_hash"]


def test_reading_every_thread_asks_slack_for_replies_only_where_there_are_some(slack):
    documents = read_source(source(lookback_hours=96), "run-1", interfaces=INTERFACES)
    assert [item["link"] for item in documents] == [link(slack.report), link(slack.old)]
    replies = [arguments["ts"] for method, arguments in FakeSlack.calls if method == "conversations.replies"]
    assert replies == [slack.report]


def test_a_thread_the_bot_started_and_a_link_from_elsewhere_are_not_evidence(slack):
    with pytest.raises(ValueError, match="the bot started it"):
        read_source(source(), "run-1", links=[link(slack.bot_post)], interfaces=INTERFACES)
    with pytest.raises(ValueError, match="Slack thread not found"):
        read_source(source(), "run-1", links=[link("1700000000.000100")], interfaces=INTERFACES)
    for other in ("https://example.com/page", link(slack.report) + "?thread_ts=1", "file:///etc/passwd"):
        with pytest.raises(ValueError, match="must link to threads in this Source's channel"):
            read_source(source(), "run-1", links=[other], interfaces=INTERFACES)
    with pytest.raises(ValueError, match="path the Source index gives"):
        browse_source(source(), "run-1", path="../etc", interfaces=INTERFACES)


def test_what_a_person_is_told_when_slack_cannot_be_read():
    with pytest.raises(ValueError, match="needs a Slack interface on AgentOS"):
        browse_source(source(), "run-1", interfaces=[])
    other = {**source(), "reference": "#private-plans"}
    with pytest.raises(ValueError, match="The Slack bot is not in #private-plans. Invite it"):
        browse_source(other, "run-1", interfaces=INTERFACES)
    FakeSlack.refuse = {"conversations.history": {"error": "missing_scope", "needed": "channels:history"}}
    with pytest.raises(ValueError, match="lacks the channels:history permission.*reinstall the app"):
        browse_source(source(), "run-1", interfaces=INTERFACES)


def test_the_channel_and_the_bot_identity_are_looked_up_once(slack):
    for _ in range(3):
        browse_source(source(), "run-1", path=slack.report, interfaces=INTERFACES)
    methods = [method for method, _ in FakeSlack.calls]
    assert methods.count("auth.test") == 1 and methods.count("users.conversations") == 1
    assert methods.count("conversations.replies") == 3


# ----------------------------------------------------------------- through the manager and the tools


def chat_context():
    return RunContext(run_id="chat-run", session_id="chat-session", user_id="alice")


def routine_context():
    context = chat_context()
    context.authorization = _RoutineAuthorization(None, routine_id="routine", goal_id=None)
    return context


@pytest.mark.parametrize("use_async", [False, True])
def test_a_proposal_carries_the_thread_link_as_its_evidence(tmp_path, slack, use_async):
    if use_async:
        db = AsyncSqliteDb(db_file=str(tmp_path / "company.db"))
        manager = AsyncCompanyManager(db, interfaces=INTERFACES)
    else:
        db = SqliteDb(db_file=str(tmp_path / "company.db"))
        manager = CompanyManager(db, interfaces=INTERFACES)

    async def run():
        async def call(method, **arguments):
            result = getattr(manager, method)(**arguments)
            return await result if use_async else result

        goal = await call("create", name="Product quality")
        saved = await call("create_source", goal_id=goal["id"], type="slack", reference="#bugs")
        index = await call("browse_source", source_id=saved["id"], run_id="run-1")
        thread = await call("browse_source", source_id=saved["id"], run_id="run-1", path=index["data"][0]["path"])
        proposal = {
            "title": "Fix the 500 on large exports",
            "brief": "Alice reports that " + SENTENCE + ".",
            "proposal_key": index["data"][0]["path"],
            "evidence_links": [thread["link"]],
            "evidence_hashes": {thread["link"]: thread["content_hash"]},
        }
        task = await call("intake", source_id=saved["id"], run_id="run-1", proposal=proposal)
        assert task["status"] == "backlog"
        assert [item["link"] for item in task["evidence"]] == [link(slack.report)]
        # The same thread proposed again is the same Task.
        again = await call("intake", source_id=saved["id"], run_id="run-2", proposal=proposal)
        assert again["id"] == task["id"]

    asyncio.run(run())


@pytest.mark.parametrize("use_async", [False, True])
def test_super_agent_adds_a_channel_by_name_for_a_person_in_chat(tmp_path, use_async):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    goal = CompanyManager(db).create(name="Product quality")
    tools = CompanyTools(db, interfaces=INTERFACES)
    agent = Agent(id="superagent")

    def add(reference, context, **arguments):
        arguments = {"_agno_agent": agent, "_agno_run_context": context, **arguments}
        if use_async:
            return asyncio.run(tools.aadd_goal_source(goal["id"], reference, **arguments))
        return tools.add_goal_source(goal["id"], reference, **arguments)

    row = json.loads(add("#bugs", chat_context(), config={"lookback_hours": 48}))
    assert (row["type"], row["reference"], row["config"]["lookback_hours"]) == ("slack", "#bugs", 48)
    assert "wait for a person to accept them" in row["note"]
    # The same request again returns the Source that exists.
    assert json.loads(add("#bugs", chat_context(), config={"lookback_hours": 48}))["id"] == row["id"]
    # A channel the bot is not in is refused before anything is saved.
    with pytest.raises(ValueError, match="The Slack bot is not in #roadmap"):
        add("#roadmap", chat_context())
    # A run with no person present cannot open a channel to itself.
    with pytest.raises(PermissionError, match="Only a calling human may add a Slack channel Source"):
        add("#bugs", routine_context())
    assert db.get_sources(goal_id=goal["id"])[1] == 1
    # A page is still a website Source.
    assert json.loads(add("https://docs.agno.com", chat_context()))["type"] == "website"
    # A Goal created in chat takes the channel as one of its Sources.
    declared = [Source(type="slack", reference="#bugs")]
    arguments = {"sources": declared, "_agno_agent": agent, "_agno_run_context": chat_context()}
    if use_async:
        created = json.loads(asyncio.run(tools.acreate_company_goal("Quality", **arguments)))
    else:
        created = json.loads(tools.create_company_goal("Quality", **arguments))
    (saved,) = db.get_sources(goal_id=created["id"])[0]
    assert (saved["type"], saved["reference"]) == ("slack", "#bugs")
    db.close()


# ----------------------------------------------------------------- auto-accept


@pytest.fixture
def policy(tmp_path):
    value = PolicySystem(tmp_path)
    value.os.interfaces = INTERFACES
    value.manager.interfaces = INTERFACES
    yield value
    value.db.close()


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
            "brief": "Alice reports that " + SENTENCE + ".",
            "proposal_key": slack.report,
            "evidence_links": [thread["link"]],
            "evidence_hashes": {thread["link"]: thread["content_hash"]},
        },
    )
    return saved, task


def test_a_proposal_from_a_slack_channel_waits_for_a_person_under_the_default_policy(policy, slack):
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
