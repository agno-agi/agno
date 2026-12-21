"""Super Agent in Slack: Task results derived from stored rows and posted once into the thread that started them."""

import asyncio
import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from slack_sdk.errors import SlackApiError

from agno.agent import Agent
from agno.db.json import JsonDb
from agno.db.schemas import tasks as tasks_schema
from agno.db.schemas.tasks import task_run_id
from agno.db.sqlite import SqliteDb
from agno.models.response import ToolExecution
from agno.os import AgentOS, CompanyConfig
from agno.os.authz import Authorization
from agno.os.interfaces.slack import delivery as delivery_module
from agno.os.interfaces.slack.company import _RESULT_EVENT, CompanyBridge, TaskDelivery
from agno.os.interfaces.slack.helpers import LookupCache
from agno.os.interfaces.slack.ids import view_choice_block_id
from agno.registry import Registry
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.session.agent import AgentSession
from agno.session.team import TeamSession
from agno.team import Team

from .conftest import slack_error

SECRET = "slack-company-tests-secret-at-least-32-bytes"
ENTITY_ID = "superagent"
THREAD = "1708123456.000100"
SESSION_ID = f"{ENTITY_ID}:C123:{THREAD}"
BOT = "U0SUPERAGENT"


class FakeSlack:
    """A Slack thread: replies page 100 at a time, and posted messages join the thread with their metadata."""

    def __init__(self, root_user: str = "U_ALICE", replies: Optional[List[Dict[str, Any]]] = None):
        self.root: Dict[str, Any] = {"user": root_user, "ts": THREAD}
        self.thread: List[Dict[str, Any]] = list(replies or [])
        self.emails: Dict[str, str] = {}
        self.chat_postMessage = AsyncMock(side_effect=self._post)
        self.chat_update = AsyncMock()
        self.conversations_replies = AsyncMock(side_effect=self._replies)
        self.users_info = AsyncMock(side_effect=self._users_info)

    async def _post(self, **kwargs: Any) -> Dict[str, Any]:
        text = kwargs.get("markdown_text") or kwargs.get("text")
        self.thread.append({"bot_id": "B1", "text": text, "metadata": kwargs.get("metadata")})
        return {"ok": True, "message": {"ts": "900.1", "blocks": []}}

    async def _replies(self, channel: str, ts: str, cursor: Optional[str] = None, **kwargs: Any):
        if kwargs.get("latest"):
            # One message by its ts; Slack returns the root alongside it.
            found = [m for m in self.thread if m.get("ts") == kwargs["latest"]]
            return {"messages": [self.root, *found], "response_metadata": {"next_cursor": ""}}
        page = int(cursor or 0)
        more = (page + 1) * 100 < len(self.thread)
        return {
            "messages": self.thread[page * 100 : (page + 1) * 100],
            "response_metadata": {"next_cursor": str(page + 1) if more else ""},
        }

    async def _users_info(self, user: str) -> Dict[str, Any]:
        return {"user": {"is_email_confirmed": True, "profile": {"email": self.emails.get(user)}}}

    def posted(self) -> List[Dict[str, Any]]:
        return [call.kwargs for call in self.chat_postMessage.await_args_list]

    def marker_reads(self) -> List[Dict[str, Any]]:
        calls = self.conversations_replies.await_args_list
        return [call.kwargs for call in calls if call.kwargs.get("include_all_metadata")]


def _seed_task(db_file: str) -> Dict[str, Any]:
    """An accepted Task, made through the Company routes of an AgentOS without authorization."""
    db = SqliteDb(db_file=db_file)
    agent_os = AgentOS(
        id="seed",
        db=db,
        registry=Registry(agents=[Agent(id="writer", db=db)]),
        company=CompanyConfig(),
        telemetry=False,
    )
    client = TestClient(agent_os.get_app())
    goal = client.post("/company/goals", json={"name": "SDK"}).json()
    project = client.post("/company/projects", json={"goal_id": goal["id"], "name": "Release"}).json()
    client.post(f"/company/projects/{project['id']}/transitions", json={"target": "active", "reason": "Approved"})
    task = client.post(
        "/company/tasks",
        json={"goal_id": goal["id"], "project_id": project["id"], "title": "Investigate", "brief": "Find why"},
    ).json()
    client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": "writer"},
    ).raise_for_status()
    return db.get_task(task["id"])


def _finish_attempt(db: SqliteDb, task: Dict[str, Any], run_id: str, user_id: str, session_id: str = SESSION_ID):
    """The attempt Super Agent's turn started, then its run's saved result."""
    _start_attempt(db, task, run_id, user_id, session_id)
    _complete_attempt(db, task)


def _start_attempt(db: SqliteDb, task: Dict[str, Any], run_id: str, user_id: str, session_id: str = SESSION_ID):
    db.start_task_run(
        task["id"],
        1,
        expected_transitions=task["transitions"],
        user_id=user_id,
        requested_from={"session_id": session_id, "run_id": run_id, "team_id": ENTITY_ID},
    )


def _complete_attempt(db: SqliteDb, task: Dict[str, Any]) -> None:
    job_id = task_run_id(task["id"], 1)
    db.complete_task_run(
        task["id"],
        job_id,
        {"run_id": job_id, "status": "COMPLETED", "content": "Found it: the old IAM role."},
        expected_transitions=db.get_task(task["id"])["transitions"],
    )


def _save_turn(
    db: SqliteDb,
    run_id: str,
    user_id: str,
    session_id: str = SESSION_ID,
    session_owner: Optional[str] = None,
    message_ts: Optional[str] = THREAD,
) -> None:
    """The Super Agent turn as its session stores it: the run that started the Task from a Slack message."""
    run = TeamRunOutput(
        run_id=run_id,
        session_id=session_id,
        team_id=ENTITY_ID,
        user_id=user_id,
        status=RunStatus.completed,
        metadata={"slack_message_ts": message_ts} if message_ts else None,
    )
    owner = session_owner or user_id
    db.upsert_session(TeamSession(session_id=session_id, team_id=ENTITY_ID, user_id=owner, session_data={}))
    db.upsert_run(run, session_id=session_id, user_id=user_id)


@pytest.fixture
def company(tmp_path):
    """A Company with one Task finished from a Slack thread, served by an AgentOS without authorization."""
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    agent_os = _company_os(db)
    _finish_attempt(db, task, "slack-run", "U_ALICE")
    _save_turn(db, "slack-run", "U_ALICE")
    yield db, agent_os, task
    db.close()


def _company_os(db: SqliteDb, authorization: Any = None) -> AgentOS:
    agent_os = AgentOS(
        id="slack-company",
        db=db,
        registry=Registry(agents=[Agent(id="writer", db=db)]),
        company=CompanyConfig(),
        authorization=authorization,
        telemetry=False,
    )
    agent_os._company_app = agent_os.get_app()
    return agent_os


def _delivery(
    agent_os: AgentOS,
    db: SqliteDb,
    slack: FakeSlack,
    users: Optional[Dict[str, str]] = None,
    resolve_user_identity: bool = False,
    default_role: Optional[str] = None,
    authorize_senders: bool = False,
    markdown: bool = True,
):
    ctx = SimpleNamespace(
        company=CompanyBridge(agent_os),
        entity=Team(id=ENTITY_ID, members=[], db=db),
        entity_id=ENTITY_ID,
        bot_user_id=BOT,
        token="xoxb-company-tests",
        users=users,
        default_role=default_role,
        authorize_senders=authorize_senders,
        resolve_user_identity=resolve_user_identity,
        web=lambda: slack,
        lookup_cache=LookupCache(),
        runs=SimpleNamespace(spawn=asyncio.ensure_future),
        failing=set(),
        markdown=markdown,
        generated_views=True,
        unfurl_links=True,
        unfurl_media=True,
    )
    return TaskDelivery(ctx)


def _paged_tasks(
    db: SqliteDb,
    monkeypatch: Any,
    newer: int,
    *older: Dict[str, Any],
    delete_on_read: Optional[int] = None,
) -> List[int]:
    """Serve get_tasks from `newer` Tasks updated now, then `older`; returns the limit of each read."""
    now = int(time.time())
    rows = [{"id": f"newer-{i}", "updated_at": now, "transitions": []} for i in range(newer)]
    rows.extend(older)
    limits: List[int] = []

    def get_tasks(limit: int, page: int, **kwargs: Any):
        limits.append(limit)
        if len(limits) == delete_on_read:
            rows.pop(0)
        return rows[(page - 1) * limit : page * limit], len(rows)

    monkeypatch.setattr(db, "get_tasks", get_tasks)
    return limits


# ---------------------------------------------------------------------------
# What is posted
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sweep_posts_result_once_to_thread(company):
    db, agent_os, task = company
    before = db.get_session(SESSION_ID, None, deserialize=False)["session_data"]
    slack = FakeSlack()
    delivery = _delivery(agent_os, db, slack)
    await delivery.sweep()
    await delivery.sweep()

    [post] = slack.posted()
    assert post["channel"] == "C123" and post["thread_ts"] == THREAD
    assert post["metadata"] == {"event_type": _RESULT_EVENT, "event_payload": {"task_id": task["id"], "attempt": 1}}
    # The outcome and how to respond. The Task and attempt stay in the Slack marker.
    assert post["markdown_text"] == (
        "**Ready for review · Investigate**\n\n"
        "Found it: the old IAM role.\n\n"
        f"Reply in this thread with <@{BOT}> to accept or request changes."
    )
    assert "text" not in post and (post["unfurl_links"], post["unfurl_media"]) == (True, True)
    # The marker read starts at the attempt, so a long thread does not hide it.
    attempt_start = [t for t in db.get_task(task["id"])["transitions"] if t.get("attempt")][-1]["created_at"]
    assert slack.marker_reads()[0]["oldest"] == str(attempt_start)
    assert db.get_session(SESSION_ID, None, deserialize=False)["session_data"] == before


def _result_text(db: SqliteDb, agent_os: AgentOS, task: Dict[str, Any], channel: str = "C123", **ctx: Any) -> str:
    """The result as the sweep would post it for the Task as it is stored now."""
    row = db.get_task(task["id"])
    return asyncio.run(_delivery(agent_os, db, FakeSlack(), **ctx)._message(row, channel))


def _set_task(db: SqliteDb, task: Dict[str, Any], **fields: Any) -> None:
    """Write a Task's stored fields as a run or a move leaves them."""
    table = db._get_table(table_type="tasks")
    with db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id == task["id"]).values(**fields))


@pytest.mark.parametrize(
    "status, result, became, reply",
    [
        (
            "in_review",
            {"status": "COMPLETED", "content": "Which region?", "needs_input": "Which region?"},
            "Needs your input",
            "answer it",
        ),
        (
            "in_review",
            {"status": "ERROR", "content": "The sandbox could not start."},
            "Failed",
            "retry it or ask what went wrong",
        ),
        (
            "in_progress",
            {"status": "ERROR", "content": "The sandbox could not start."},
            "Failed",
            "retry it or ask what went wrong",
        ),
        (
            "in_progress",
            {"status": "CANCELLED", "content": "Stopped."},
            "Stopped",
            "start it again",
        ),
        ("done", {"status": "COMPLETED", "content": "Found it."}, "Done", None),
        ("cancelled", {"status": "COMPLETED", "content": "Found it."}, "Cancelled", None),
    ],
    ids=["question", "failed-in-review", "failed-in-progress", "stopped", "done", "cancelled"],
)
def test_the_result_says_what_became_of_the_task_and_what_a_reply_can_ask_for(company, status, result, became, reply):
    db, agent_os, task = company
    _set_task(db, task, status=status, result={"run_id": task_run_id(task["id"], 1), **result})
    text = _result_text(db, agent_os, task)
    lines = text.split("\n\n")
    assert lines[0] == f"**{became} · Investigate**" and lines[1] == result["content"]
    assert task["id"] not in text
    # A closed Task asks for no reply, and a question the worker's reply already holds is shown once.
    asked = [f"Reply in this thread with <@{BOT}> to {reply}."] if reply else []
    assert lines[2:] == asked


def test_a_question_at_the_end_of_a_long_report_is_shown_once(company):
    db, agent_os, task = company
    result = {"status": "COMPLETED", "content": "Progress. " * 200 + "Which region?", "needs_input": "Which region?"}
    _set_task(db, task, result={"run_id": task_run_id(task["id"], 1), **result})
    text = _result_text(db, agent_os, task)
    assert text.count("Which region?") == 1 and "Progress." not in text


def test_a_long_question_keeps_all_the_options(company):
    db, agent_os, task = company
    question = "Choose a regional deployment plan. " * 4 + "\n\n" + "Background. " * 50 + "\n\nA. Europe\nB. Asia"
    assert 700 < len(question) <= 1000
    result = {"run_id": task_run_id(task["id"], 1), "status": "COMPLETED", "needs_input": question}
    _set_task(db, task, result=result)
    text = _result_text(db, agent_os, task)
    assert question in text and "Full result" not in text


@pytest.mark.asyncio
async def test_channel_backfill_resolves_the_bot_before_any_inbound_request(company):
    db, agent_os, task = company
    slack = FakeSlack()
    slack.auth_test = AsyncMock(return_value={"user_id": BOT, "bot_id": "B1"})
    delivery = _delivery(agent_os, db, slack)
    delivery.ctx.bot_user_id = None
    await delivery.sweep()
    (post,) = slack.posted()
    assert f"with <@{BOT}>" in post["markdown_text"] and not post.get("reply_broadcast")
    assert delivery.ctx.bot_id == "B1" and delivery.ctx.bot_user_id == BOT
    await delivery._message(db.get_task(task["id"]), "C123")
    slack.auth_test.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_cold_channel_reply_waits_for_the_bot_identity_but_a_dm_does_not(company):
    db, agent_os, task = company
    slack = FakeSlack()
    slack.auth_test = AsyncMock(side_effect=TimeoutError("unavailable"))
    delivery = _delivery(agent_os, db, slack)
    delivery.ctx.bot_user_id = None
    assert "Reply in this thread to accept" in await delivery._message(db.get_task(task["id"]), "D123")
    slack.auth_test.assert_not_awaited()
    await delivery.sweep()
    assert not slack.posted() and (task["id"], 1) in delivery._retry


@pytest.mark.parametrize("status", ["backlog", "ready"])
@pytest.mark.parametrize("outcome", ["ERROR", "CANCELLED"])
@pytest.mark.asyncio
async def test_a_retained_run_is_not_delivered_after_a_move(company, status, outcome):
    db, agent_os, task = company
    row = db.get_task(task["id"])
    result = {"run_id": row["job_id"], "status": outcome, "content": "Previous attempt"}
    _set_task(db, task, result=result)
    for target in ["backlog", "ready"] if status == "ready" else ["backlog"]:
        executor = {"executor_type": "agent", "executor_id": "writer"} if target == "ready" else {}
        fields = tasks_schema.task_transition_fields(db.get_task(task["id"]), target, "Reconsider", **executor)
        _set_task(db, task, **fields)
    assert db.get_task(task["id"])["result"] == result
    slack = FakeSlack()
    delivery = _delivery(agent_os, db, slack)
    await delivery.sweep()
    assert not slack.posted() and not delivery._retry and not slack.marker_reads()


def test_a_direct_message_needs_no_mention_and_plain_text_has_no_markup(company):
    db, agent_os, task = company
    said = "Reply in this thread to accept or request changes."
    assert said in _result_text(db, agent_os, task, channel="D123")
    plain = _result_text(db, agent_os, task, markdown=False)
    assert plain.startswith("Ready for review · Investigate\n\n")
    assert task["id"] not in plain and "**" not in plain


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["COMPLETED", "ERROR"])
async def test_result_lists_the_sources_of_its_run_unless_it_failed(company, status):
    from agno.os.interfaces.slack.helpers import Source, sources_plans

    db, agent_os, task = company
    slack = FakeSlack()
    page = {"tool_name": "read_company_file", "tool_args": {"path": "wiki/a.md"}, "result": '{"content": "x"}'}
    cited = {"urls": [{"url": "https://a.example", "title": "A"}]}
    run = {"run_data": {"citations": cited, "tools": [page]}}
    job_id = db.get_task(task["id"])["job_id"]
    _set_task(db, task, result={"run_id": job_id, "status": status, "content": "The result."})
    database = SimpleNamespace(get_run=lambda run_id, deserialize: run if run_id == job_id else None)
    with patch("agno.os.routers.company.runs._TaskStarter.run_database", return_value=database):
        await _delivery(agent_os, db, slack).sweep()
    assert len(slack.posted()) == 1
    shown = [call.kwargs["blocks"] for call in slack.chat_update.await_args_list]
    sources = {"https://a.example": Source("A"), "wiki/a.md": Source(knowledge=True)}
    assert shown == ([sources_plans(sources)] if status == "COMPLETED" else [])


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["COMPLETED", "ERROR"])
async def test_result_under_a_proposal_lists_the_sources_of_its_run_unless_it_failed(company, status):
    from agno.os.interfaces.slack.helpers import Source, sources_plans

    db, agent_os, task = company
    slack = FakeSlack()
    cited = {"urls": [{"url": "https://a.example", "title": "A"}]}
    run = {"run_data": {"citations": cited}}
    job_id = db.get_task(task["id"])["job_id"]
    # Started outside Slack, so the result goes under Super Agent's post proposing the Task
    transitions = [{**entry, "requested_from": None} for entry in db.get_task(task["id"])["transitions"]]
    _set_task(db, task, transitions=transitions, result={"run_id": job_id, "status": status, "content": "The result."})
    database = SimpleNamespace(get_run=lambda run_id, deserialize: run if run_id == job_id else None)
    with (
        patch("agno.os.routers.company.runs._TaskStarter.run_database", return_value=database),
        patch.object(CompanyBridge, "_proposal_thread", AsyncMock(return_value=("C_PROPOSALS", THREAD))),
    ):
        await _delivery(agent_os, db, slack).sweep()
    (post,) = slack.posted()
    assert post["channel"] == "C_PROPOSALS"
    shown = [call.kwargs["blocks"] for call in slack.chat_update.await_args_list]
    assert shown == ([sources_plans({"https://a.example": Source("A")})] if status == "COMPLETED" else [])


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["COMPLETED", "ERROR"])
async def test_an_answer_about_a_task_lists_the_sources_of_its_run_unless_it_failed(company, status):
    from agno.os.interfaces.slack.helpers import Source, add_tool_sources
    from agno.os.manager.company_tasks import CompanyTaskTools

    db, agent_os, task = company
    job_id = db.get_task(task["id"])["job_id"]
    _set_task(db, task, result={"run_id": job_id, "status": status, "content": "The result."})
    told = await CompanyTaskTools(agent_os).aget_company_task_status(task["id"])
    run = {"run_data": {"citations": {"urls": [{"url": "https://a.example", "title": "A"}]}}}
    database = SimpleNamespace(get_run=lambda run_id, deserialize: run if run_id == job_id else None)
    ctx = SimpleNamespace(company=SimpleNamespace(agent_os=SimpleNamespace(dbs={"os": [database]})))
    sources: Dict[str, Source] = {}
    tool = ToolExecution(tool_name="get_company_task_status", toolkit="company_tasks", result=told)
    await add_tool_sources(ctx, [tool], sources)
    assert sources == ({"https://a.example": Source("A")} if status == "COMPLETED" else {})


@pytest.mark.asyncio
async def test_a_plain_text_interface_posts_the_result_as_text(company):
    db, agent_os, task = company
    slack = FakeSlack()
    await _delivery(agent_os, db, slack, markdown=False).sweep()
    [post] = slack.posted()
    assert post["text"].startswith("Ready for review · Investigate") and "markdown_text" not in post
    assert (post["mrkdwn"], post["parse"]) == (False, "none")


def test_a_long_reply_is_cut_and_says_where_the_rest_is(company):
    db, agent_os, task = company
    _set_task(db, task, result={"run_id": task_run_id(task["id"], 1), "status": "COMPLETED", "content": "x" * 2000})
    lines = _result_text(db, agent_os, task).split("\n\n")
    assert lines[1] == "x" * 700 + "…" and lines[2] == "Full result on the Task in AgentOS."


def test_task_preview_preserves_the_conclusion_and_pr_link(company):
    db, agent_os, task = company
    summary = "The patch fixes only the first case. The remaining cases are fixed locally. Nothing has been pushed."
    link = "https://github.com/example/site/pull/42"
    content = summary + "\n\n## Checks\n- **Tests** passed.\n\n" + "Details " * 150 + link
    _set_task(db, task, result={"run_id": task_run_id(task["id"], 1), "status": "COMPLETED", "content": content})
    body = _result_text(db, agent_os, task)
    assert body.split("\n\n")[1:4] == [summary, f"[PR #42]({link})", "Full result on the Task in AgentOS."]
    assert task["id"] not in body


@pytest.mark.asyncio
async def test_markdown_results_preserve_quotes_and_code_without_enabling_worker_mentions(company):
    db, agent_os, task = company
    content = "> Review this line.\n\n```python\na -> b\nif x < y:\n    return x\n```"
    result = {
        "run_id": task_run_id(task["id"], 1),
        "status": "COMPLETED",
        "content": content + "\n\n<@U123> <!channel> <!subteam^S123|team> @here @@channel",
    }
    _set_task(db, task, title="Check x < y <@U456>", result=result)
    slack = FakeSlack()
    await _delivery(agent_os, db, slack).sweep()
    [post] = slack.posted()
    text = post["markdown_text"]
    assert "Check x < y" in text and content in text
    assert "<!" not in text and "@here" not in text and "@channel" not in text
    assert text.count("<@") == 1 and f"with <@{BOT}>" in text


def test_worker_output_cannot_notify_the_channel(company):
    db, agent_os, task = company
    result = {
        "run_id": task_run_id(task["id"], 1),
        "status": "ERROR",
        "content": "Access denied. <!channel> <@U123> @here",
    }
    _set_task(db, task, result=result)
    body = _result_text(db, agent_os, task, markdown=False)
    assert "Access denied." in body and "<!" not in body and "<@U123>" not in body and "@here" not in body


def _save_task_run(db: SqliteDb, task: Dict[str, Any], tools: Optional[List[ToolExecution]] = None) -> None:
    """The run of the Task's attempt as the worker's session stores it."""
    row = db.get_task(task["id"])
    run = RunOutput(
        run_id=row["job_id"], session_id=row["session_id"], agent_id="writer", status=RunStatus.completed, tools=tools
    )
    db.upsert_session(AgentSession(session_id=row["session_id"], agent_id="writer", session_data={}))
    db.upsert_run(run, session_id=row["session_id"], user_id=None)


def test_a_run_that_recorded_nothing_says_so_and_one_that_recorded_work_adds_no_line(company):
    db, agent_os, task = company
    nothing = "The run recorded no commands, tool calls or files."
    # The run is not stored yet: nothing is known about what it recorded, so nothing is said.
    assert nothing not in _result_text(db, agent_os, task)
    _save_task_run(db, task)
    lines = _result_text(db, agent_os, task).split("\n\n")
    assert lines[1:3] == ["Found it: the old IAM role.", nothing] and lines[3].startswith("Reply in this thread")
    _save_task_run(db, task, tools=[ToolExecution(tool_name="run_shell_command", tool_args={"command": "ls"})])
    text = _result_text(db, agent_os, task)
    assert nothing not in text and "evidence" not in text.lower()


def test_a_result_of_an_earlier_run_is_not_shown_for_this_attempt(company):
    db, agent_os, task = company
    _set_task(db, task, result={"run_id": "an-earlier-run", "status": "COMPLETED", "content": "Old words."})
    assert "Old words." not in _result_text(db, agent_os, task)


@pytest.mark.parametrize(
    "turn",
    [
        {"message_ts": None},
        {"session_id": f"other-agent:C123:{THREAD}"},
        {"session_id": f"{ENTITY_ID}:{THREAD}"},
    ],
    ids=["no-slack-message", "other-entity", "legacy-session"],
)
@pytest.mark.asyncio
async def test_sweep_skips_task_not_started_here(tmp_path, turn):
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    session_id = turn.pop("session_id", SESSION_ID)
    _finish_attempt(db, task, "slack-run", "U_ALICE", session_id=session_id)
    _save_turn(db, "slack-run", "U_ALICE", session_id=session_id, **turn)
    slack = FakeSlack()
    await _delivery(_company_os(db), db, slack).sweep()
    assert slack.posted() == []


# ---------------------------------------------------------------------------
# Delivered marker and retries
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sweep_retries_failed_post_once(company, monkeypatch):
    monkeypatch.setattr(delivery_module, "_RETRY_MIN", 0.0)
    # The sweeps run two minutes after the Task finished, so only a held mark covers it again.
    later = time.time() + 120
    monkeypatch.setattr(delivery_module, "time", SimpleNamespace(time=lambda: later, monotonic=time.monotonic))
    db, agent_os, task = company
    slack = FakeSlack()
    slack.chat_postMessage.side_effect = [
        SlackApiError("ratelimited", {"ok": False, "error": "ratelimited"}),
        {"ok": True},
    ]
    delivery = _delivery(agent_os, db, slack)

    await delivery.sweep()
    # The mark holds at the failed Task, so the next sweep covers it again.
    assert delivery._mark <= db.get_task(task["id"])["updated_at"]
    await delivery.sweep()
    await delivery.sweep()
    assert slack.chat_postMessage.await_count == 2
    assert delivery._retry == {}


@pytest.mark.asyncio
async def test_marker_found_on_third_page(company):
    db, agent_os, task = company
    replies: List[Dict[str, Any]] = [{"user": "U_ALICE", "text": f"reply {n}"} for n in range(300)]
    replies[250]["metadata"] = {"event_type": _RESULT_EVENT, "event_payload": {"task_id": task["id"], "attempt": 1}}
    slack = FakeSlack(replies=replies)
    await _delivery(agent_os, db, slack).sweep()

    assert slack.posted() == []
    reads = slack.marker_reads()
    assert [read.get("cursor") for read in reads] == [None, "1", "2"]
    assert all(read["oldest"] and read["include_all_metadata"] for read in reads)


@pytest.mark.asyncio
async def test_failed_history_read_is_retried_not_posted(company, monkeypatch):
    db, agent_os, task = company
    warnings: List[str] = []
    monkeypatch.setattr(delivery_module, "log_warning", warnings.append)
    slack = FakeSlack()
    slack.conversations_replies.side_effect = SlackApiError("missing_scope", {"ok": False, "error": "missing_scope"})
    delivery = _delivery(agent_os, db, slack)
    await delivery.sweep()

    assert slack.posted() == []
    assert len(warnings) == 1 and task["id"] in warnings[0] and "missing_scope" in warnings[0]
    assert (task["id"], 1) in delivery._retry


@pytest.mark.asyncio
async def test_permanent_slack_error_is_not_retried(company, monkeypatch):
    db, agent_os, task = company
    warnings: List[str] = []
    monkeypatch.setattr(delivery_module, "log_warning", warnings.append)
    slack = FakeSlack()
    slack.chat_postMessage.side_effect = slack_error("not_in_channel")
    delivery = _delivery(agent_os, db, slack)
    await delivery.sweep()
    await delivery.sweep()

    assert slack.chat_postMessage.await_count == 1
    assert len(warnings) == 1 and "not_in_channel" in warnings[0]
    assert delivery._retry == {} and (task["id"], 1) in delivery._done


@pytest.mark.asyncio
async def test_post_failing_past_retry_limit_is_given_up(company, monkeypatch):
    monkeypatch.setattr(delivery_module, "_RETRY_MIN", 0.0)
    monkeypatch.setattr(delivery_module, "_RETRY_LIMIT", 2)
    db, agent_os, task = company
    warnings: List[str] = []
    monkeypatch.setattr(delivery_module, "log_warning", warnings.append)
    slack = FakeSlack()
    slack.chat_postMessage.side_effect = slack_error("internal_error")
    delivery = _delivery(agent_os, db, slack)
    for _ in range(4):
        await delivery.sweep()

    assert slack.chat_postMessage.await_count == 3
    assert "not retrying" in warnings[-1]
    assert delivery._retry == {} and (task["id"], 1) in delivery._done


@pytest.mark.asyncio
async def test_rate_limited_post_is_not_given_up(company, monkeypatch):
    monkeypatch.setattr(delivery_module, "_RETRY_MIN", 0.0)
    monkeypatch.setattr(delivery_module, "_RETRY_LIMIT", 2)
    db, agent_os, task = company
    slack = FakeSlack()
    slack.chat_postMessage.side_effect = slack_error("ratelimited")
    delivery = _delivery(agent_os, db, slack)
    for _ in range(4):
        await delivery.sweep()

    assert slack.chat_postMessage.await_count == 4
    assert (task["id"], 1) in delivery._retry and (task["id"], 1) not in delivery._done


@pytest.mark.asyncio
async def test_restart_backfills_unposted_result(company):
    db, agent_os, task = company
    slack = FakeSlack()
    slack.chat_postMessage.side_effect = SlackApiError("fatal_error", {"ok": False, "error": "fatal_error"})
    # The first process fails to post, then stops with the Task in its in-memory retry set.
    await _delivery(agent_os, db, slack).sweep()
    slack.chat_postMessage.side_effect = slack._post

    await _delivery(agent_os, db, slack).sweep()
    # A third start finds the marker in the thread.
    await _delivery(agent_os, db, slack).sweep()
    assert len(slack.posted()) == 2 and len([m for m in slack.thread if m.get("metadata")]) == 1


@pytest.mark.asyncio
async def test_session_save_after_post_does_not_repost(company):
    db, agent_os, task = company
    slack = FakeSlack()

    async def post_while_a_turn_saves(**kwargs: Any) -> Dict[str, Any]:
        # A concurrent turn rewrites the whole session row between the post and any later sweep.
        _save_turn(db, "slack-run", "U_ALICE")
        return await slack._post(**kwargs)

    slack.chat_postMessage.side_effect = post_while_a_turn_saves
    await _delivery(agent_os, db, slack).sweep()
    slack.chat_postMessage.side_effect = slack._post
    # A new process (no in-memory record) finds the marker in Slack and posts nothing.
    await _delivery(agent_os, db, slack).sweep()
    assert slack.chat_postMessage.await_count == 1


@pytest.mark.asyncio
async def test_sweep_posts_result_committed_late(tmp_path, monkeypatch):
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    _start_attempt(db, task, "slack-run", "U_ALICE")
    _save_turn(db, "slack-run", "U_ALICE")
    # The sweeps run ahead of the database clock, by less than the mark overlap.
    ahead = time.time() + delivery_module._MARK_OVERLAP // 2
    monkeypatch.setattr(delivery_module, "time", SimpleNamespace(time=lambda: ahead, monotonic=time.monotonic))
    slack = FakeSlack()
    delivery = _delivery(_company_os(db), db, slack)
    await delivery.sweep()
    # The result lands inside the first sweep's overlap, before that sweep started; only the second sees it.
    committed = int(ahead) - delivery_module._MARK_OVERLAP // 2
    with monkeypatch.context() as clock:
        clock.setattr(tasks_schema, "time", SimpleNamespace(time=lambda: committed))
        _complete_attempt(db, db.get_task(task["id"]))
    assert db.get_task(task["id"])["updated_at"] == committed
    await delivery.sweep()
    assert len(slack.posted()) == 1


@pytest.mark.asyncio
async def test_sweep_skips_tasks_before_mark(company):
    db, agent_os, task = company
    slack = FakeSlack()
    delivery = _delivery(agent_os, db, slack)
    delivery._mark = int(time.time()) + 60
    await delivery.sweep()
    assert slack.conversations_replies.await_count == 0 and slack.posted() == []


@pytest.mark.asyncio
async def test_sweep_posts_result_shifted_onto_a_read_page(company, monkeypatch):
    db, agent_os, task = company
    # Newer Tasks fill the first page; the finished Task is older than the mark overlap, first on the second.
    older = {**db.get_task(task["id"]), "updated_at": int(time.time()) - 2 * delivery_module._MARK_OVERLAP}
    # Retention deletes a first-page Task between the reads, so every later row moves up one.
    limits = _paged_tasks(db, monkeypatch, delivery_module._PAGE_SIZE, older, delete_on_read=2)
    slack = FakeSlack()
    await _delivery(agent_os, db, slack).sweep()
    assert len(limits) == 2
    [post] = slack.posted()
    assert post["metadata"]["event_payload"] == {"task_id": task["id"], "attempt": 1}


@pytest.mark.asyncio
async def test_multi_page_sweep_doubles_each_read_from_the_top(company, monkeypatch):
    db, agent_os, _ = company
    page_size = delivery_module._PAGE_SIZE
    limits = _paged_tasks(db, monkeypatch, 3 * page_size + page_size // 2)
    await _delivery(agent_os, db, FakeSlack()).sweep()
    # Each read starts from the top with twice the last limit.
    assert limits == [page_size, 2 * page_size, 4 * page_size]


# ---------------------------------------------------------------------------
# Participants: the run's user wrote the Slack message that started the run, in that thread
# ---------------------------------------------------------------------------
def _authorized_company(
    tmp_path, run_user: str, message_ts: str = THREAD, session_owner: Optional[str] = None, audit: bool = False
):
    auth = Authorization(verification_keys=[SECRET], algorithm="HS256", audit=audit)
    # Super Agent is run through its own scope: a type-wide teams:run does not reach it
    auth.define_role("asker", [f"teams:{ENTITY_ID}:run", "tasks:read"])
    auth.define_role("runner", [f"teams:{ENTITY_ID}:run"])
    auth.assign("alice", "asker").assign("bob", "asker").assign("carol", "runner")
    auth.assign("slack-bot", "asker").assign("slack-runner", "runner")
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    agent_os = _company_os(db, authorization=auth)
    _finish_attempt(db, task, "run-1", run_user)
    _save_turn(db, "run-1", run_user, message_ts=message_ts, session_owner=session_owner)
    return db, agent_os


USERS = {"U_ALICE": "alice", "U_BOB": "bob", "U_CAROL": "carol"}
BOB_REPLY = "1708123456.000200"
# The bot's generated view whose choice Bob answered
BOB_VIEW = "1708123456.000300"


@pytest.mark.parametrize(
    "run_user, message_ts, root_user, posted",
    [
        # The root message itself: a DM or a new thread, message_ts == thread_ts.
        ("alice", THREAD, "U_ALICE", True),
        # Bob's reply under Alice's root, in the session Alice's first message created.
        ("bob", BOB_REPLY, "U_ALICE", True),
        # Bob's run naming Alice's message: a message by another user.
        ("bob", THREAD, "U_ALICE", False),
        # Forged metadata: no such message in the thread.
        ("bob", "1708123456.000999", "U_ALICE", False),
        # Carol wrote the message but can no longer read Tasks.
        ("carol", THREAD, "U_CAROL", False),
        # Bob's choice on the view offered to him.
        ("bob", BOB_VIEW, "U_ALICE", True),
        # Alice's run naming the view offered to Bob.
        ("alice", BOB_VIEW, "U_ALICE", False),
    ],
    ids=[
        "root-message",
        "reply-under-others-root",
        "other-users-message",
        "no-such-message",
        "access-revoked",
        "choice-on-own-view",
        "choice-on-others-view",
    ],
)
@pytest.mark.asyncio
async def test_authorization_posts_only_message_authors_task(tmp_path, run_user, message_ts, root_user, posted):
    db, agent_os = _authorized_company(tmp_path, run_user, message_ts, session_owner="alice")
    view = {
        "user": BOT,
        "bot_id": "B1",
        "ts": BOB_VIEW,
        "blocks": [{"type": "context", "block_id": view_choice_block_id("U_BOB")}],
    }
    slack = FakeSlack(root_user=root_user, replies=[{"user": "U_BOB", "ts": BOB_REPLY}, view])
    await _delivery(agent_os, db, slack, users=USERS).sweep()
    assert bool(slack.posted()) is posted


@pytest.mark.asyncio
async def test_a_choice_is_its_owners_turn_before_any_inbound_request(tmp_path):
    db, agent_os = _authorized_company(tmp_path, "bob", BOB_VIEW, session_owner="alice")
    view = {
        "user": BOT,
        "bot_id": "B1",
        "ts": BOB_VIEW,
        "blocks": [{"type": "context", "block_id": view_choice_block_id("U_BOB")}],
    }
    slack = FakeSlack(replies=[view])
    slack.auth_test = AsyncMock(return_value={"user_id": BOT, "bot_id": "B1"})
    delivery = _delivery(agent_os, db, slack, users=USERS)
    delivery.ctx.bot_user_id = None
    await delivery.sweep()
    assert slack.posted()
    slack.auth_test.assert_awaited_once()


@pytest.mark.parametrize("run_user, decision", [("alice", "access.allowed"), ("carol", "access.denied")])
@pytest.mark.asyncio
async def test_a_result_posted_or_held_back_is_recorded_as_a_read_of_its_task(tmp_path, run_user, decision):
    db, agent_os = _authorized_company(tmp_path, run_user, audit=True)
    slack = FakeSlack(root_user=f"U_{run_user.upper()}")
    await _delivery(agent_os, db, slack, users=USERS).sweep()
    (task,), _ = db.get_tasks()
    rows = agent_os._company_app.state.authz_audit.read_decisions()
    # Carol can no longer read Tasks, so her result is held back and recorded as a refused read
    assert [(row["action"], row["actor"], row["target"]) for row in rows] == [
        (decision, run_user, f"SLACK /company/tasks/{task['id']}")
    ]


@pytest.mark.parametrize("failing", ["post", "provider", "directory"])
@pytest.mark.asyncio
async def test_a_result_retried_after_a_failure_is_recorded_once_posted(tmp_path, monkeypatch, failing):
    monkeypatch.setattr(delivery_module, "_RETRY_MIN", 0.0)
    later = time.time() + 120
    monkeypatch.setattr(delivery_module, "time", SimpleNamespace(time=lambda: later, monotonic=time.monotonic))
    db, agent_os = _authorized_company(tmp_path, "alice", audit=True)
    state, slack, down = agent_os._company_app.state, FakeSlack(), [True]
    original_post, original_check = slack._post, state.authorization_provider.aauthorize_route

    async def post(**kwargs: Any):
        if failing == "post" and down[0]:
            raise slack_error("internal_error")
        return await original_post(**kwargs)

    async def check(*args: Any, **kwargs: Any):
        if failing == "provider" and down[0]:
            raise RuntimeError("roles down")
        return await original_check(*args, **kwargs)

    async def is_disabled(user_id: str) -> bool:
        if down[0]:
            raise RuntimeError("directory down")
        return False

    slack.chat_postMessage.side_effect = post
    monkeypatch.setattr(state.authorization_provider, "aauthorize_route", check)
    if failing == "directory":
        monkeypatch.setattr(state, "user_store", SimpleNamespace(ais_disabled=is_disabled), raising=False)
        monkeypatch.setattr(state, "user_directory_fail_closed", True, raising=False)
    delivery = _delivery(agent_os, db, slack, users=USERS)

    await delivery.sweep()
    down[0] = False
    await delivery.sweep()

    # A failed post or a check that could not be made is retried; only the post that went through is allowed
    (task,), _ = db.get_tasks()
    target = f"SLACK /company/tasks/{task['id']}"
    rows = sorted((row["action"], row["actor"], row["target"]) for row in state.authz_audit.read_decisions())
    refused = [] if failing == "post" else [("access.denied", "alice", target)]
    assert [m["metadata"]["event_payload"] for m in slack.thread] == [{"task_id": task["id"], "attempt": 1}]
    assert rows == [("access.allowed", "alice", target), *refused]


@pytest.mark.asyncio
async def test_a_second_choice_on_a_view_is_its_owners_turn(tmp_path):
    from agno.os.interfaces.slack import handlers
    from agno.os.interfaces.slack.views import SlackView

    # The Task was started from Bob's second choice; both picks are marked on the view, and every button stays
    db, agent_os = _authorized_company(tmp_path, "bob", BOB_VIEW, session_owner="alice")
    blocks = SlackView(title="Next", question="What next?", choices=["Review bugs", "Check workload"]).blocks("U_BOB")
    view = {"user": BOT, "bot_id": "B1", "ts": BOB_VIEW, "blocks": handlers._mark_choices(blocks, [1, 0])}
    slack = FakeSlack(root_user="U_ALICE", replies=[view])
    await _delivery(agent_os, db, slack, users=USERS).sweep()
    assert slack.posted()


@pytest.mark.parametrize(
    "users, default_role, posted",
    [
        (None, "slack-bot", True),
        (None, "slack-runner", False),
        (None, None, False),
        (USERS, "slack-bot", True),
        (USERS, None, False),
    ],
    ids=[
        "default-role-reads-tasks",
        "default-role-cannot-read-tasks",
        "no-default-role",
        "not-in-users-default-role-reads-tasks",
        "not-in-users-no-default-role",
    ],
)
@pytest.mark.asyncio
async def test_unmapped_user_gets_result_through_the_default_role(tmp_path, users, default_role, posted):
    # A user users= does not map runs as the Slack id, and the default role holds the access
    db, agent_os = _authorized_company(tmp_path, "U_DAVE")
    slack = FakeSlack(root_user="U_DAVE")
    await _delivery(agent_os, db, slack, users=users, default_role=default_role).sweep()
    assert bool(slack.posted()) is posted


@pytest.mark.parametrize(
    "role, disabled, users, default_role, posted",
    [
        ("asker", False, None, None, True),
        # The run's user is asked again before a delayed post: disabled, or moved to a role that cannot read Tasks
        ("asker", True, None, None, False),
        ("runner", False, None, None, False),
        # Their own role decides, not the Slack default role, which is for a sender who holds none
        ("runner", False, None, "slack-bot", False),
        (None, False, None, "slack-bot", True),
        # A sender users= leaves out is their own user
        ("asker", False, USERS, None, True),
    ],
    ids=["own-role", "disabled", "lesser-role", "own-role-not-the-default", "default-role", "not-in-users"],
)
@pytest.mark.asyncio
async def test_a_senders_result_follows_their_own_user_as_it_is_now(
    tmp_path, role, disabled, users, default_role, posted
):
    from agno.os.authz import UserDirectory

    auth = Authorization(verification_keys=[SECRET], algorithm="HS256")
    auth.define_role("asker", [f"teams:{ENTITY_ID}:run", "tasks:read"])
    auth.define_role("runner", [f"teams:{ENTITY_ID}:run"])
    auth.define_role("slack-bot", [f"teams:{ENTITY_ID}:run", "tasks:read"])
    directory = UserDirectory()
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    agent_os = AgentOS(
        id="slack-company",
        db=db,
        registry=Registry(agents=[Agent(id="writer", db=db)]),
        company=CompanyConfig(),
        authorization=auth,
        user_directory=directory,
        telemetry=False,
    )
    agent_os._company_app = agent_os.get_app()
    # Without resolve_user_identity the sender's user is their Slack member id
    directory.upsert("U_DAVE")
    if role:
        auth.assign("U_DAVE", role)
    directory.set_disabled("U_DAVE", disabled)
    _finish_attempt(db, task, "run-1", "U_DAVE")
    _save_turn(db, "run-1", "U_DAVE")
    slack = FakeSlack(root_user="U_DAVE")
    await _delivery(agent_os, db, slack, users=users, default_role=default_role, authorize_senders=True).sweep()
    assert bool(slack.posted()) is posted


@pytest.mark.asyncio
async def test_shutdown_mid_sweep_keeps_access_check(tmp_path):
    db, agent_os = _authorized_company(tmp_path, "carol")
    slack = FakeSlack(root_user="U_CAROL")

    async def replies_during_shutdown(*args: Any, **kwargs: Any):
        # The Company app is cleared while a sweep reads the thread; the sweep keeps the app it started with.
        agent_os._company_app = None
        return await slack._replies(*args, **kwargs)

    slack.conversations_replies.side_effect = replies_during_shutdown
    await _delivery(agent_os, db, slack, users=USERS).sweep()
    assert slack.posted() == []


# A user-token post carries both the human's user id and the app's bot id
@pytest.mark.parametrize("bot_id", [None, "B_APP"], ids=["user-post", "user-token-post"])
@pytest.mark.asyncio
async def test_email_identity_gets_result(tmp_path, bot_id):
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    _finish_attempt(db, task, "slack-run", "alice@example.com")
    _save_turn(db, "slack-run", "alice@example.com")
    slack = FakeSlack(root_user="U_ALICE")
    slack.root["bot_id"] = bot_id
    slack.emails["U_ALICE"] = "alice@example.com"
    await _delivery(_company_os(db), db, slack, resolve_user_identity=True).sweep()
    assert len(slack.posted()) == 1


BOT_MESSAGE = "1708123456.000300"


@pytest.mark.parametrize(
    "run_user, message_ts, lookup, found",
    [
        (
            "alice@example.com",
            THREAD,
            "users_info",
            {"user": {"is_email_confirmed": True, "profile": {"email": "alice@example.com"}}},
        ),
        ("B_HOOK", BOT_MESSAGE, "bots_info", {"bot": {"name": "Deploy hook"}}),
    ],
    ids=["user", "bot"],
)
@pytest.mark.asyncio
async def test_failed_identity_lookup_is_retried(tmp_path, monkeypatch, run_user, message_ts, lookup, found):
    monkeypatch.setattr(delivery_module, "_RETRY_MIN", 0.0)
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    _finish_attempt(db, task, "slack-run", run_user)
    _save_turn(db, "slack-run", run_user, message_ts=message_ts)
    slack = FakeSlack(root_user="U_ALICE", replies=[{"bot_id": "B_HOOK", "ts": BOT_MESSAGE}])
    setattr(
        slack,
        lookup,
        AsyncMock(side_effect=[SlackApiError("ratelimited", {"ok": False, "error": "ratelimited"}), found]),
    )
    delivery = _delivery(_company_os(db), db, slack, resolve_user_identity=True)

    await delivery.sweep()
    assert slack.posted() == [] and (task["id"], 1) in delivery._retry
    await delivery.sweep()
    assert len(slack.posted()) == 1 and delivery._retry == {}


@pytest.mark.asyncio
async def test_authorization_off_trusts_caller_user_id(tmp_path):
    # Documented limit: without authorization a run's user_id is caller-supplied, so a REST caller
    # naming Alice's principal and thread gets its Task result posted there.
    db_file = str(tmp_path / "company.db")
    task = _seed_task(db_file)
    db = SqliteDb(db_file=db_file)
    _finish_attempt(db, task, "rest-run", "alice")
    _save_turn(db, "rest-run", "alice")
    slack = FakeSlack(root_user="U_ALICE")
    await _delivery(_company_os(db), db, slack, users=USERS).sweep()
    assert len(slack.posted()) == 1


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_start_spawns_and_loop_survives_failing_sweep(company, monkeypatch):
    db, agent_os, task = company
    monkeypatch.setattr(delivery_module, "_SWEEP_SECONDS", 0.01)
    delivery = _delivery(agent_os, db, FakeSlack())
    sweeps: List[int] = []

    async def failing_sweep() -> None:
        sweeps.append(1)
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(delivery, "sweep", failing_sweep)
    await delivery.start()
    assert sweeps == []
    while len(sweeps) < 2:
        await asyncio.sleep(0.01)
    task_handle = delivery._task
    await delivery.stop()
    assert task_handle is not None and task_handle.cancelled()


@pytest.mark.asyncio
async def test_failing_sweep_logs_once_until_a_sweep_succeeds(company, monkeypatch):
    db, agent_os, task = company
    monkeypatch.setattr(delivery_module, "_SWEEP_SECONDS", 0.01)
    errors: List[str] = []
    monkeypatch.setattr(delivery_module, "log_error", errors.append)
    delivery = _delivery(agent_os, db, FakeSlack())
    # Three failures, one success, then failures again.
    outcomes = [False, False, False, True, False, False]
    sweeps: List[int] = []

    async def sweep() -> None:
        sweeps.append(1)
        if not outcomes[min(len(sweeps), len(outcomes)) - 1]:
            raise RuntimeError("database unavailable")

    monkeypatch.setattr(delivery, "sweep", sweep)
    await delivery.start()
    while len(sweeps) < len(outcomes):
        await asyncio.sleep(0.01)
    await delivery.stop()

    assert len(errors) == 2 and all("database unavailable" in e for e in errors)


@pytest.mark.asyncio
async def test_loop_stops_when_db_has_no_task_support(company, tmp_path, monkeypatch):
    db, agent_os, _ = company
    monkeypatch.setattr(delivery_module, "_SWEEP_SECONDS", 0.01)
    warnings: List[str] = []
    monkeypatch.setattr(delivery_module, "log_warning", warnings.append)
    agent_os._company_db = JsonDb(db_path=str(tmp_path / "json"))
    delivery = _delivery(agent_os, db, FakeSlack())
    await delivery.start()
    assert delivery._task is not None
    await asyncio.wait_for(delivery._task, timeout=1)

    assert len(warnings) == 1 and "not supported" in warnings[0]
