"""With OSManager(proactive=True), Super Agent posts the company's waiting decisions in Slack: each decision once."""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agno.company.manager import CompanyManager
from agno.db.schemas.scheduler import PROACTIVE_SCHEDULE_ID, Schedule
from agno.db.sqlite import SqliteDb
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, CompanyConfig, OSManager, Proactive
from agno.os.authz import Authorization
from agno.os.interfaces.slack.company import CompanyBridge, TaskDelivery
from agno.os.interfaces.slack.context import resolve_proactive_thread
from agno.os.interfaces.slack.helpers import LookupCache
from agno.os.manager import finished_work, linked_work, proactive
from agno.registry import Registry
from agno.run import RunContext
from tests.unit.os.test_company_decision_tools import SECRET as TOKEN_SECRET
from tests.unit.os.test_company_decision_tools import headers
from tests.unit.os.test_mini_agent_tasks import ScriptedModel

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

SECRET = "proactive-tests-secret-at-least-32-bytes"
# The names the AgentOS template ships with.
CHANNEL = "#agentos"
CHANNEL_ID = "C0AGENTOS"
BOT = "U0SUPERAGENT"
TOKEN = "xoxb-proactive-tests"
GOAL = "this-agentos"
UPGRADE = "Upgrade to Agno 3.3.2"
FOUND = f"**{UPGRADE}** is proposed by the maintenance Routine and nobody has accepted it."
REPLY_LINE = f"Reply in this thread: <@{BOT}> **start it**"
DAY = 24 * 60 * 60


def slack_refusal(code):
    """An answer from Slack that refuses the call."""
    error = RuntimeError(code)
    error.response = Mock(data={"ok": False, "error": code})  # type: ignore[attr-defined]
    return error


class Checker(ScriptedModel):
    """Super Agent's model. Each run gives its planned answer, and records all it was sent and offered."""

    def __init__(self):
        super().__init__()
        self.plans: list = []
        self.runs: list = []
        # Called while the model is choosing, to change the company under it.
        self.meanwhile = None

    def invoke(self, messages, tools=None, **kwargs):
        reply = self.plans.pop(0) if self.plans else "done"
        self.runs.append(
            {
                "sent": "\n".join(str(m.content) for m in messages if m.role == "user"),
                "system": "\n".join(str(m.content) for m in messages if m.role == "system"),
                "offered": {tool["function"]["name"] for tool in tools or []},
                "history": [str(m.content) for m in messages if m.from_history],
            }
        )
        if self.meanwhile is not None:
            self.meanwhile()
        return ModelResponse(role="assistant", content=reply, response_usage=MessageMetrics())


class FakeSlack:
    """A Slack interface as a check uses it, with a workspace that records what it is asked."""

    type = "slack"

    def __init__(self, team, prefix="/slack"):
        self.team, self.prefix = team, prefix
        self.bot_user_id = BOT
        self.channels = [{"id": CHANNEL_ID, "name": "agentos", "is_member": True}]
        self.messages: list = []
        self.calls: list = []
        self.refuses: dict = {}
        # Pages of other people's messages that come before the proactive posts in the channel's history.
        self.pages_before = 0
        # An error Slack answers with after it took the message.
        self.fails_after_taking = None
        self.cursors: list = []
        # What happens right before Slack answers a page of history, by page.
        self.before_page: dict = {}
        # The replies under a message, by the message's timestamp.
        self.replies: dict = {}
        self.ctx = SimpleNamespace(markdown=True, unfurl_links=True, unfurl_media=False, web=lambda: self, token=TOKEN)

    async def astart(self):
        pass

    async def aclose(self):
        pass

    def _call(self, method):
        self.calls.append(method)
        if method in self.refuses:
            raise self.refuses[method]

    @property
    def posts(self):
        return [message["sent"] for message in self.messages]

    async def auth_test(self):
        self._call("auth.test")
        return {"ok": True, "user_id": self.bot_user_id}

    async def conversations_list(self, **kwargs):
        self._call("conversations.list")
        return {"ok": True, "channels": self.channels}

    async def conversations_info(self, channel):
        self._call("conversations.info")
        found = next((item for item in self.channels if item["id"] == channel), None)
        if found is None:
            raise slack_refusal("channel_not_found")
        return {"ok": True, "channel": found}

    async def conversations_history(self, **kwargs):
        self._call("conversations.history")
        self.cursors.append(kwargs.get("cursor"))
        page = int(kwargs.get("cursor") or 0)
        if not kwargs.get("cursor"):
            self.pass_began = time.time()
        happens = self.before_page.pop(page, None)
        if happens:
            happens()
        if page < self.pages_before:
            chatter = [{"ts": f"1796492000.{page:06d}", "text": "lunch?"}]
            return {"ok": True, "messages": chatter, "response_metadata": {"next_cursor": str(page + 1)}}
        # A search that goes on from a cursor reads older pages: what Slack showed since its first page is
        # above them, and it does not see that.
        seen = [m for m in self.messages if not kwargs.get("cursor") or m["landed"] < self.pass_began]
        # A search that ends at a time does not see what Slack showed after it.
        seen = [m for m in seen if not kwargs.get("latest") or m["landed"] <= float(kwargs["latest"])]
        return {"ok": True, "messages": [{"ts": m["ts"], "metadata": m["sent"]["metadata"]} for m in seen]}

    async def conversations_replies(self, **kwargs):
        self._call("conversations.replies")
        posted = [m for m in self.messages if m["ts"] == kwargs["ts"]]
        replies = self.replies.get(kwargs["ts"], [])
        if posted:
            top = {"ts": kwargs["ts"], "user": posted[0]["user"], "metadata": posted[0]["sent"]["metadata"]}
            return {"ok": True, "messages": [top, *replies]}
        return {"ok": True, "messages": [{"ts": kwargs["ts"], "text": "lunch?"}, *replies]}

    async def chat_postMessage(self, **message):
        self._call("chat.postMessage")
        if message.get("thread_ts"):
            # A reply joins its thread and is no message of the channel.
            reply = {"ts": f"{message['thread_ts']}{len(self.calls)}", "sent": message, "metadata": message["metadata"]}
            self.replies.setdefault(message["thread_ts"], []).append(reply)
            return {"ok": True, "channel": message["channel"], "ts": reply["ts"]}
        # Whether the client would send the post again on its own after a dropped connection.
        self.resends = getattr(self, "retry_handlers", ["the client's default"]) != []
        landed = time.time()
        ts = f"{int(landed)}.{len(self.messages) + 1:06d}"
        self.messages.append({"ts": ts, "sent": message, "landed": landed, "user": self.bot_user_id})
        if self.fails_after_taking is not None:
            raise self.fails_after_taking
        return {"ok": True, "channel": CHANNEL_ID, "ts": ts}


class System:
    """An AgentOS with Company, Super Agent, Slack and the template's Goal, on a database a restart keeps."""

    def __init__(
        self, tmp_path, setting=True, slack=True, scheduler=True, company=True, workspace=None, model=None, **settings
    ):
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.db = SqliteDb(db_file=str(tmp_path / "os.db"))
        self.model = model or Checker()
        self.os = AgentOS(
            id="proactive",
            db=self.db,
            registry=Registry(),
            manager=OSManager(model=self.model, access_docs=False, proactive=setting),
            scheduler=scheduler,
            telemetry=False,
            goals=CompanyConfig() if company else False,
            **settings,
        )
        self.app = self.os.get_app()
        # The lifespans publish the app to Super Agent's tools; these tests have no lifespan.
        self.os._manager_app = self.os._company_app = self.app
        self.slack = workspace or FakeSlack(self.os.manager)
        self.slack.team = self.os.manager
        self.slack.ctx.company = CompanyBridge(self.os)
        if slack:
            self.os.interfaces.append(self.slack)
        self.company = CompanyManager(self.db) if company else None
        if company and self.company.get(GOAL) is None:
            self.company.create(
                id=GOAL,
                name="AgentOS maintenance",
                objective="Keep this AgentOS up to date with its upstream template.",
            )

    def propose(self, title=UPGRADE, goal_id=GOAL, **fields):
        return self.company.create_task(title=title, goal_id=goal_id, brief="Open a pull request.", **fields)

    def put(self, task_id, **fields):
        """Write a Task's stored fields as a run or a move leaves them."""
        table = self.db._get_table(table_type="tasks")
        with self.db.Session() as session, session.begin():
            session.execute(table.update().where(table.c.id == task_id).values(**fields))

    def in_review(self, title, attempt=1, goal_id=GOAL, **result):
        """A Task whose attempt ended and waits in review."""
        task = self.propose(title, goal_id=goal_id)
        self.finish(task["id"], attempt, **result)
        return task

    def finish(self, task_id, attempt, answered=0, started_in=None, **result):
        """The Task's attempt ended and it waits in review. answered counts the answers people gave before it.

        started_in is the Slack channel and thread whose conversation with Super Agent started the attempt.
        """
        now = int(time.time())
        answers = [
            {"target": "ready", "answers": {"attempt": number, "question": "asked"}, "created_at": now}
            for number in range(1, answered + 1)
        ]
        started = {"target": "in_progress", "attempt": attempt, "created_at": now}
        if started_in:
            session_id = f"{self.os._manager.config.id}:{started_in[0]}:{started_in[1]}"
            started["requested_from"] = {"session_id": session_id, "run_id": "slack-run", "team_id": "superagent"}
        history = [*answers, started, {"target": "in_review", "created_at": now}]
        self.put(task_id, status="in_review", transitions=history, result={"status": "COMPLETED", **result})

    def age_attempt(self, task_id):
        """An attempt whose delivery window expired before the latest edit."""
        history = self.db.get_task(task_id)["transitions"]
        for entry in history:
            entry["created_at"] -= proactive._DELIVERY_SECONDS + 1
        self.put(task_id, transitions=history, updated_at=int(time.time()))

    def deliver(self, task_id, attempt, thread_ts):
        """The attempt's result is posted in the thread, as Task delivery marks it."""
        mark = {"event_type": "agno_task_result", "event_payload": {"task_id": task_id, "attempt": attempt}}
        self.slack.replies.setdefault(thread_ts, []).append({"ts": f"{thread_ts}1", "metadata": mark})

    def check(self, item=None, message=None, later=(), answer=None):
        """One proactive check, as the schedule runs it. The model answers as planned, when it is asked at all."""
        if answer is None:
            answer = json.dumps({"item": item, "message": message, "later": list(later)})
        self.model.plans.append(answer)
        result = asyncio.run(proactive._run_proactive_check(self.os, SimpleNamespace(timeout_seconds=30)))
        # A plan no model run used belongs to no later check.
        self.model.plans.clear()
        return result

    def receipts(self):
        return asyncio.run(proactive._ProactiveReceipts(self.db).aload())[0]

    def age(self, days):
        """Make every receipt as old as if its check ran this many days ago."""

        async def rewrite():
            store = proactive._ProactiveReceipts(self.db)
            receipts, version = await store.aload()
            for receipt in receipts:
                receipt["at"] = int(time.time()) - days * DAY
                if "claimed_at" in receipt:
                    receipt["claimed_at"] = receipt["at"]
            await store.asave(receipts, version)

        asyncio.run(rewrite())

    def thread(self, ts, channel=CHANNEL_ID):
        return asyncio.run(proactive._aproactive_thread(self.os, channel, ts))

    def delivery(self, token=TOKEN):
        ctx = SimpleNamespace(
            company=self.slack.ctx.company,
            entity=self.os.manager,
            entity_id=self.os._manager.config.id,
            token=token,
            bot_user_id=self.slack.bot_user_id,
            users=None,
            default_role=None,
            authorize_senders=False,
            resolve_user_identity=False,
            web=lambda: self.slack,
            lookup_cache=LookupCache(),
            failing=set(),
            markdown=True,
            unfurl_links=True,
            unfurl_media=False,
        )
        return TaskDelivery(ctx)

    def sweep(self, token=TOKEN):
        """One sweep of Task delivery through the Slack interface that serves Super Agent, as a new process runs it."""
        asyncio.run(self.delivery(token).sweep())
        return [reply["sent"] for replies in self.slack.replies.values() for reply in replies if "sent" in reply]

    def restart(self, tmp_path):
        """The same database and the same Slack workspace, in a new process."""
        self.db.close()
        return System(tmp_path, workspace=self.slack)

    def close(self):
        self.db.close()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    finished_work._latest_run.clear()
    monkeypatch.setenv(proactive.CHANNEL_ENV, CHANNEL)
    monkeypatch.setattr(proactive, "_SETTLE_SECONDS", -1)
    # The scripted model stands in for a provider that is sent the message before the person's.
    monkeypatch.setattr(linked_work, "_delivers", lambda model: True)
    yield


@pytest.fixture
def system(tmp_path):
    value = System(tmp_path)
    yield value
    value.close()


def ensure(system):
    return asyncio.run(proactive._ensure_proactive_schedule(system.os))


def resolve(system):
    return asyncio.run(proactive._aresolve_destination(system.os))


def instructions(system):
    return "\n".join(system.os.manager.instructions(RunContext(run_id="r", session_id="s", user_id="alice")))


def tally(result, **expected):
    """Whether a check counted exactly this; a count not named is zero."""
    names = ("waiting", "new", "posted", "passed", "dropped", "model_runs")
    assert {name: result["output"][name] for name in names} == {name: expected.get(name, 0) for name in names}
    return True


# ----------------------------------------------------------------- the setting


def test_proactive_is_off_by_default_and_true_takes_every_default(monkeypatch):
    assert OSManager().proactive is None and OSManager(proactive=False).proactive is None
    on = OSManager(proactive=True).proactive
    assert isinstance(on, Proactive)
    assert (on.channel, on.cron, on.timezone, on.interface, on.instructions) == (
        None,
        "*/15 * * * *",
        "UTC",
        None,
        None,
    )
    # True reads its channel from the environment, at the time it is needed.
    assert proactive._channel(on) == CHANNEL
    monkeypatch.setenv(proactive.CHANNEL_ENV, "  ")
    assert proactive._channel(on) is None
    # A named channel overrides the environment and keeps the default cadence.
    named = Proactive(channel="#platform")
    assert proactive._channel(named) == "#platform" and named.cron == "*/15 * * * *"
    digest = Proactive(channel="#platform", cron="0 9 * * 1-5", timezone="Europe/London")
    assert (digest.cron, digest.timezone) == ("0 9 * * 1-5", "Europe/London")
    assert Proactive(channel="").channel is None


def test_values_that_cannot_run_are_refused_when_the_setting_is_made():
    for wrong in ({"cron": "every hour"}, {"cron": ""}, {"timezone": "Europe/Atlantis"}):
        with pytest.raises(ValueError):
            Proactive(channel=CHANNEL, **wrong)
    with pytest.raises(TypeError):
        Proactive(channel=7)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        OSManager(proactive="#agentos")  # type: ignore[arg-type]


def test_a_check_says_exactly_what_it_still_lacks(tmp_path, monkeypatch):
    ready = System(tmp_path / "ready")
    assert proactive._missing(ready.os) is None
    assert proactive._missing(System(tmp_path / "off", setting=False).os) is None
    lacks = {
        "no-scheduler": (dict(scheduler=False), "the scheduler is off. Set AgentOS(scheduler=True)."),
        "no-company": (dict(company=False), "Goals are off. Set AgentOS(goals=GoalsConfig())."),
        "no-slack": (dict(slack=False), "no Slack interface serves Super Agent. Attach Slack(team=agent_os.manager)."),
    }
    for name, (settings, said) in lacks.items():
        assert proactive._missing(System(tmp_path / name, **settings).os) == said
    monkeypatch.delenv(proactive.CHANNEL_ENV)
    assert proactive._missing(ready.os) == (
        "no Slack channel is set. Set AGENTOS_PROACTIVE_CHANNEL or Proactive(channel=...)."
    )


def test_several_slack_interfaces_need_one_to_be_named(system):
    other_team = FakeSlack(team=object(), prefix="/slack/support")
    second = FakeSlack(system.os.manager, prefix="/slack/ops")
    system.os.interfaces[:] = [other_team, system.slack, second]
    assert proactive._missing(system.os) == (
        "several Slack interfaces serve Super Agent (/slack, /slack/ops). Name one with Proactive(interface=...)."
    )
    system.os._manager.config.proactive = Proactive(interface="/slack/ops")
    assert proactive._missing(system.os) is None and resolve(system).interface is second
    # One that serves another team is never used: a reply in the thread would not reach Super Agent.
    system.os._manager.config.proactive = Proactive(interface="/slack/support")
    assert proactive._missing(system.os) == "no Slack interface with prefix /slack/support serves Super Agent."


@pytest.mark.parametrize("unset", [None, "", "  "])
def test_with_no_channel_agentos_starts_and_says_once_what_is_missing(tmp_path, monkeypatch, unset):
    from fastapi.testclient import TestClient

    from agno.os import app as os_app
    from agno.utils import log

    said, warned = [], []
    monkeypatch.setattr(os_app, "log_info", lambda message: said.append(message))
    monkeypatch.setattr(log.logger, "warning", lambda *args, **kwargs: warned.append(args))
    if unset is None:
        monkeypatch.delenv(proactive.CHANNEL_ENV)
    else:
        monkeypatch.setenv(proactive.CHANNEL_ENV, unset)
    system = System(tmp_path)
    with TestClient(system.app) as client:
        assert client.get("/health").status_code == 200
        stored = system.db.get_schedule(PROACTIVE_SCHEDULE_ID)
    result = system.check(item=1, message=FOUND)
    told = instructions(system)
    system.close()
    assert [message for message in said if "proactive" in message] == [
        "Super Agent's proactive checks are off: no Slack channel is set. "
        "Set AGENTOS_PROACTIVE_CHANNEL or Proactive(channel=...)."
    ]
    assert stored is None and system.slack.calls == [] and system.model.runs == []
    assert result["status"] == "failed" and "no Slack channel is set" in result["error"]
    # Asked where it posts, Super Agent has the setup problem to answer with.
    assert "They are turned on but cannot run: no Slack channel is set." in told
    assert not [args for args in warned if "roactive" in str(args)]


# ----------------------------------------------------------------- the destination


def test_a_channel_name_is_resolved_once_through_the_interface_that_serves_super_agent(system):
    found = resolve(system)
    assert (found.channel, found.channel_id, found.channel_name, found.bot_user_id) == (
        CHANNEL,
        CHANNEL_ID,
        "agentos",
        BOT,
    )
    assert found.problem is None and found.interface is system.slack and found.label == "#agentos (C0AGENTOS)"
    assert resolve(system) is found
    assert system.slack.calls == ["auth.test", "conversations.list"]
    assert "AgentOS posts them to the Slack channel #agentos (C0AGENTOS)." in instructions(system)


def test_a_channel_id_is_checked_with_slack(system):
    system.os._manager.config.proactive = Proactive(channel=CHANNEL_ID)
    found = resolve(system)
    assert found.problem is None and found.label == "#agentos (C0AGENTOS)"
    assert system.slack.calls == ["auth.test", "conversations.info"]


@pytest.mark.parametrize(
    "arrange, problem",
    [
        (
            lambda slack: slack.channels.clear(),
            "Slack has no channel named #agentos that the bot can see. Invite the bot to it, or set the channel's ID.",
        ),
        (
            lambda slack: slack.channels[0].update(is_member=False),
            "the bot is not a member of #agentos (C0AGENTOS). Invite it to the channel.",
        ),
        (
            lambda slack: slack.refuses.update({"auth.test": slack_refusal("account_inactive")}),
            "Slack refused the lookup of #agentos: account_inactive.",
        ),
    ],
)
def test_a_channel_slack_cannot_resolve_is_surfaced_and_nothing_runs(system, arrange, problem):
    arrange(system.slack)
    system.propose()
    result = system.check(item=1, message=FOUND)
    assert result["status"] == "failed" and result["error"] == f"Proactive checks cannot post: {problem}"
    assert system.model.runs == [] and system.slack.posts == []
    assert f"They are turned on but cannot post: {problem}" in instructions(system)
    # The problem is looked up again, so fixing Slack is enough.
    system.slack.refuses.clear()
    system.slack.channels[:] = [{"id": CHANNEL_ID, "name": "agentos", "is_member": True}]
    assert system.check(item=1, message=FOUND)["output"]["posted"] == 1


def test_startup_says_a_channel_slack_cannot_find_and_agentos_still_starts(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    warned = []
    monkeypatch.setattr(proactive, "log_warning", lambda message: warned.append(message))
    monkeypatch.setenv(proactive.CHANNEL_ENV, "#agentoss")
    system = System(tmp_path)
    with TestClient(system.app) as client:
        assert client.get("/health").status_code == 200
        deadline = time.time() + 5
        while not warned and time.time() < deadline:
            time.sleep(0.02)
    system.close()
    assert warned == [
        "Super Agent's proactive checks cannot post: Slack has no channel named #agentoss that the bot can see. "
        "Invite the bot to it, or set the channel's ID."
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("setting", ["upgraded", "fresh", "paused", "off"])
async def test_startup_warns_only_when_active_checks_skip_findings(tmp_path, monkeypatch, setting):
    from agno.os.authz import SCHEDULER

    warned = []
    monkeypatch.setattr(proactive, "log_warning", warned.append)
    auth = Authorization(verification_keys=[TOKEN_SECRET], algorithm="HS256")
    system = System(tmp_path, setting=setting != "off", authorization=auth)
    try:
        if setting != "fresh":
            # An earlier installation and an admin removing these grants leave the same stored role.
            await auth._aprovision_service_accounts(system.os._service_account_db)
            await auth.aset_role_scopes(
                "scheduler", [scope for scope in SCHEDULER if not scope.startswith("findings:")]
            )
        if setting == "paused":
            await proactive._ensure_proactive_schedule(system.os)
            system.db.update_schedule(PROACTIVE_SCHEDULE_ID, enabled=False)
            warned.clear()
        async with system.app.router.lifespan_context(system.app):
            scopes = await auth.aget_role_scopes("scheduler")
            finding_scopes = {scope for scope in scopes if scope.startswith("findings:")}
            if setting == "fresh":
                assert finding_scopes == {"findings:read", "findings:write"}
            else:
                assert not finding_scopes
            if setting == "upgraded":
                assert system.db.get_schedule(PROACTIVE_SCHEDULE_ID)["enabled"]
                assert len(warned) == 1
                assert "grant findings:read to the 'scheduler' role" in warned[0]
            else:
                assert not warned
    finally:
        system.close()


def test_super_agent_is_told_nothing_about_proactive_posts_while_they_are_off(tmp_path):
    off = System(tmp_path, setting=False)
    assert "Proactive posts:" not in instructions(off)
    off.close()


# ----------------------------------------------------------------- the schedule


def test_the_schedule_is_created_and_kept_in_step_with_the_setting(system):
    row = ensure(system)
    assert (row["id"], row["cron_expr"], row["timezone"]) == (PROACTIVE_SCHEDULE_ID, "*/15 * * * *", "UTC")
    assert row["enabled"] and row["user_id"] is None and row["next_run_at"]
    # It carries no message: fired as a plain schedule it starts nothing.
    assert row["endpoint"] == "/teams/superagent/runs" and not row["payload"]
    assert ensure(system)["updated_at"] == row["updated_at"]
    system.os._manager.config.proactive = Proactive(cron="0 9 * * 1-5", timezone="Europe/London")
    changed = ensure(system)
    assert (changed["cron_expr"], changed["timezone"]) == ("0 9 * * 1-5", "Europe/London")
    schedules, _ = system.db.get_schedules()
    assert [schedule["id"] for schedule in schedules] == [PROACTIVE_SCHEDULE_ID]


def test_the_schedule_is_off_while_something_is_missing_and_comes_back(system, monkeypatch):
    ensure(system)
    monkeypatch.setenv(proactive.CHANNEL_ENV, "")
    off = ensure(system)
    assert not off["enabled"] and off["disabled_reason"] == "proactive_off"
    monkeypatch.setenv(proactive.CHANNEL_ENV, CHANNEL)
    back = ensure(system)
    assert back["enabled"] and back["disabled_reason"] is None
    system.os._manager.config.proactive = None
    assert not ensure(system)["enabled"]


def test_a_schedule_an_administrator_paused_stays_paused(system):
    ensure(system)
    system.db.update_schedule(PROACTIVE_SCHEDULE_ID, enabled=False)
    assert not ensure(system)["enabled"]


def test_no_schedule_is_created_while_the_check_cannot_run(tmp_path):
    system = System(tmp_path, slack=False)
    assert ensure(system) is None and system.db.get_schedule(PROACTIVE_SCHEDULE_ID) is None
    system.close()


def test_the_schedule_executor_runs_the_check_in_this_process(system, monkeypatch):
    from agno.company.routines import _CompanyScheduleExecutor

    ran = []

    async def check(agent_os, schedule, *, include_findings):
        assert include_findings
        ran.append((agent_os, schedule.id))
        return {"status": "success"}

    monkeypatch.setattr(proactive, "_run_proactive_check", check)
    executor = _CompanyScheduleExecutor(system.os, system.app, base_url="http://agentos", internal_service_token="t")
    schedule = Schedule.from_dict(ensure(system))
    assert asyncio.run(executor._call_endpoint(schedule)) == {"status": "success"}
    assert ran == [(system.os, PROACTIVE_SCHEDULE_ID)]


def test_super_agents_schedule_list_names_the_check_as_agentos_own():
    from agno.tools.agentos import _schedule_manager

    assert _schedule_manager({"id": PROACTIVE_SCHEDULE_ID, "user_id": None}) == {
        "managed_by": "proactive_check",
        "owner": None,
        "an_administrator_can": ["pause", "resume"],
    }


# ----------------------------------------------------------------- what waits on a person


def decisions(system):
    return asyncio.run(proactive._adecisions(system.os))


def numbers(system):
    """The number each waiting item has in the list a check is shown, by title."""
    return {item["title"]: number for number, item in enumerate(decisions(system), start=1)}


def test_every_active_goal_counts_with_no_enrollment_an_existing_one_and_a_new_one(system):
    existing = system.propose()
    # A Goal made later, as Super Agent makes one in a conversation, needs nothing more.
    created = system.company.create(name="SDK issues", objective="Fix what people report.")
    reported = system.propose("Fix the login redirect", goal_id=created["id"])
    found = decisions(system)
    assert {(item["item_id"], item["goal_id"]) for item in found} == {
        (existing["id"], GOAL),
        (reported["id"], created["id"]),
    }
    listed = numbers(system)
    system.check(item=listed["Fix the login redirect"], message="The login redirect fix is proposed.")
    posted = [receipt["item_id"] for receipt in system.receipts() if receipt["state"] == "posted"]
    assert len(system.slack.posts) == 1 and posted == [reported["id"]]
    shown = system.model.runs[0]["sent"]
    assert f'{listed[UPGRADE]}. Task "{UPGRADE}" under Goal "AgentOS maintenance"' in shown
    assert f'{listed["Fix the login redirect"]}. Task "Fix the login redirect" under Goal "SDK issues"' in shown


def test_the_model_is_shown_only_work_under_active_goals_and_has_no_tool_to_read_more(system):
    kept = system.propose()
    running = system.propose("Bump the base image")
    system.put(running["id"], status="in_progress")
    archived = system.company.create(name="Old launch")
    system.propose("Write the launch post", goal_id=archived["id"])
    gone = system.propose("Email the launch list", goal_id=archived["id"])
    system.company.archive(archived["id"])
    system.put(gone["id"], status="in_progress")
    system.company.create_task(title="A loose note", brief="No Goal holds this.")
    loose = system.company.create_task(title="Rotate the payroll key", brief="No Goal holds this.")
    system.put(loose["id"], status="in_progress")
    assert [item["item_id"] for item in decisions(system)] == [kept["id"]]
    result = system.check(item=1, message=FOUND)
    run = system.model.runs[0]
    # No tool is offered, so nothing but this text can reach the post.
    assert run["offered"] == set() and run["history"] == []
    # The schedule's run record, which people who read schedules can see, holds no prompt and no passed-over title.
    assert result["input"] is None
    seen = run["system"] + run["sent"] + json.dumps(result["output"])
    assert UPGRADE in run["sent"]
    assert '- "Bump the base image" (running), Goal "AgentOS maintenance"' in run["sent"]
    for outside in ("Write the launch post", "Email the launch list", "A loose note", "Rotate the payroll key"):
        assert outside not in seen
    # The run is not a run of the served Team: its hooks, tools and conversations are untouched.
    assert system.os.manager.tool_hooks is None and system.db.get_sessions(deserialize=False)[0] == []


def test_each_kind_of_waiting_work_has_one_action_and_the_version_it_is_checked_against(system):
    proposed = system.propose()
    finished = system.in_review("Write the changelog", attempt=2, content="Done.")
    asked = system.in_review("Write the deploy checklist", needs_input="Which guide should I use?")
    failed = system.propose("Sync the docs")
    system.put(
        failed["id"],
        status="in_review",
        result={"status": "ERROR"},
        transitions=[{"target": "in_progress", "attempt": 3, "created_at": 1}],
    )
    # A cancelled run leaves its Task in review. It is not finished work and is not raised for a retry.
    cancelled = system.in_review("Rebuild the index", content="Cancelled.")
    system.put(cancelled["id"], result={"status": "CANCELLED", "content": "Cancelled."})
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    found = {item["item_id"]: item for item in decisions(system)}
    assert set(found) == {proposed["id"], finished["id"], asked["id"], failed["id"], project["id"]}
    assert (found[proposed["id"]]["kind"], found[proposed["id"]]["version"]) == ("proposed", {"updated_at": None})
    assert found[proposed["id"]]["action"]["reply"] == "Reply in this thread: {mention} **start it**"
    assert (found[finished["id"]]["kind"], found[finished["id"]]["version"]) == ("in_review", {"attempt": 2})
    assert (found[failed["id"]]["kind"], found[failed["id"]]["version"]) == ("failed", {"attempt": 3})
    assert found[failed["id"]]["action"]["name"] == "retry"
    # A Task whose run asked a question is not finished work.
    assert found[asked["id"]]["kind"] == "needs_input" and found[asked["id"]]["question"] == "Which guide should I use?"
    assert found[asked["id"]]["action"]["name"] == "answer_and_retry"
    assert (found[project["id"]]["item_type"], found[project["id"]]["action"]["name"]) == ("project", "approve")


def test_a_decision_is_the_proposal_or_the_open_question_not_its_words_age_or_attempt(system):
    task = system.propose()
    first = decisions(system)[0]["key"]
    system.put(task["id"], title="Upgrade to Agno 3.3.2 now", updated_at=int(time.time()) + 60)
    assert decisions(system)[0]["key"] == first
    system.finish(task["id"], 1, needs_input="Which staging guide?")
    asked = decisions(system)[0]["key"]
    # A later attempt that asks again in other words, with no answer in between, asks the same thing.
    system.finish(task["id"], 2, needs_input="Can you link the staging guide?")
    assert decisions(system)[0]["key"] == asked
    # A person answered: what the Task asks after that is another question.
    system.finish(task["id"], 3, answered=1, needs_input="Which region should I deploy to?")
    assert decisions(system)[0]["key"] != asked
    # Finished work is one decision per attempt.
    system.finish(task["id"], 3)
    reviewed = decisions(system)[0]["key"]
    system.finish(task["id"], 4)
    assert decisions(system)[0]["key"] != reviewed


def test_intake_gives_one_target_version_one_task_and_a_newer_target_another(system, tmp_path):
    page = tmp_path / "upstream.md"
    page.write_text("agno==3.3.2\n")
    source = system.company.create_source(goal_id=GOAL, type="markdown", reference=str(page))

    def propose(run_id, key, title, brief):
        link, observed = next(
            (item["link"], item["content_hash"]) for item in system.company.read_source(source["id"], run_id)
        )
        proposal = dict(
            title=title, brief=brief, proposal_key=key, evidence_links=[link], evidence_hashes={link: observed}
        )
        return system.company.intake(
            source_id=source["id"], run_id=run_id, proposal=proposal, routine_id="agentos-maintenance"
        )

    first = propose("run-1", "upgrade-agno-3.3.2", UPGRADE, "Upstream pins agno 3.3.2. This installation runs 3.3.1.")
    posted = system.check(item=1, message=FOUND)
    assert tally(posted, waiting=1, new=1, posted=1, model_runs=1)
    assert 'Proposed by the Routine "agentos-maintenance", from what it read at "' in system.model.runs[0]["sent"]
    # The Routine reads again: other words, and the upstream file changed so its hash did. Same key, same Task.
    page.write_text("agno==3.3.2\n# released with a fix\n")
    again = propose("run-2", "upgrade-agno-3.3.2", "Move to Agno 3.3.2", "The template now pins 3.3.2.")
    assert again["id"] == first["id"] and again["title"] == UPGRADE
    for _ in range(2):
        assert tally(system.check(item=1, message=FOUND), waiting=1)
    # Upstream moves on: another target is another Task, and one more post.
    page.write_text("agno==3.3.3\n")
    newer = propose("run-3", "upgrade-agno-3.3.3", "Upgrade to Agno 3.3.3", "Upstream pins agno 3.3.3.")
    assert newer["id"] != first["id"]
    assert tally(system.check(item=1, message="Upstream moved to 3.3.3."), waiting=2, new=1, posted=1, model_runs=1)
    assert tally(system.check(item=1, message="x"), waiting=2)
    assert [post["markdown_text"].split("\n")[0] for post in system.slack.posts] == [FOUND, "Upstream moved to 3.3.3."]


# ----------------------------------------------------------------- one check


def test_nothing_waiting_means_no_model_run_and_no_post(system):
    result = system.check(item=1, message=FOUND)
    assert result["status"] == "success" and result["run_id"] is None and result["input"] is None
    assert result["output"] == {
        "waiting": 0,
        "new": 0,
        "posted": 0,
        "passed": 0,
        "dropped": 0,
        "model_runs": 0,
        "channel": CHANNEL_ID,
    }
    assert system.model.runs == [] and system.slack.posts == [] and system.receipts() == []


def test_a_check_raises_one_decision_and_says_the_one_reply_that_acts_on_it(system):
    task = system.propose()
    result = system.check(item=1, message=FOUND)
    assert result["status"] == "success" and result["error"] is None
    assert tally(result, waiting=1, new=1, posted=1, model_runs=1)
    assert result["output"]["raised"] == UPGRADE and result["input"] is None
    receipt = system.receipts()[0]
    # One top-level post to the resolved channel, marked so a later check can find it there.
    assert system.slack.posts == [
        {
            "channel": CHANNEL_ID,
            "metadata": {"event_type": "agno_proactive_offer", "event_payload": {"offer_id": receipt["id"]}},
            "markdown_text": f"{FOUND}\n\n{REPLY_LINE}",
            "unfurl_links": True,
            "unfurl_media": False,
        }
    ]
    # The receipt says which proposal was asked, where, and what the reply is checked against.
    assert (receipt["state"], receipt["item_id"], receipt["title"]) == ("posted", task["id"], UPGRADE)
    assert (receipt["channel"], receipt["channel_id"], receipt["ts"]) == (
        CHANNEL,
        CHANNEL_ID,
        system.slack.messages[0]["ts"],
    )
    assert receipt["action"]["name"] == "accept_and_start" and receipt["version"] == {"updated_at": None}
    assert receipt["run_id"] == result["run_id"] and not {"detail", "question", "source"} & set(receipt)
    run = system.model.runs[0]
    assert run["sent"].startswith("Proactive check from AgentOS, for the Slack channel #agentos (C0AGENTOS).")
    assert f'1. Task "{UPGRADE}" under Goal "AgentOS maintenance": it is proposed and waits' in run["sent"]
    assert '   Its brief: "Open a pull request."' in run["sent"]
    assert "   One reply can: start it, which accepts the proposed Task and starts the work." in run["sent"]
    assert "Would a decision today unblock work" in run["system"] and "you have no tools" in run["system"]
    assert system.db.get_task(task["id"])["status"] == "backlog"


def test_proposal_keeps_related_pr_when_the_summary_omits_it(system):
    task = system.propose()
    link = "https://github.com/example/site/pull/42"
    system.put(task["id"], brief=f"Check the earlier fix in {link} before starting.")
    system.check(item=1, message="Should I investigate?")
    assert f"Related · [example/site#42]({link})" in system.slack.posts[0]["markdown_text"]


def test_proposal_keeps_the_issue_when_the_summary_omits_it(system):
    task = system.propose()
    link = "https://github.com/example/site/issues/52"
    system.put(task["id"], brief=f"Investigate {link}.")
    system.check(item=1, message="Should I investigate?")
    assert f"[example/site#52]({link})" in system.slack.posts[0]["markdown_text"]


def test_the_settings_own_instructions_are_part_of_what_a_check_is_asked(system):
    system.os._manager.config.proactive = Proactive(instructions="Leave out Tasks in review.")
    system.propose()
    system.check(item=None)
    assert "From the people who run this AgentOS: Leave out Tasks in review." in system.model.runs[0]["sent"]


def test_review_post_asks_for_the_decision_and_keeps_it_with_the_review(system):
    task = system.in_review(
        "Handle negative retry counts",
        content="The patch rejects negative values. Normalizing to zero is an alternative.",
    )
    question = "Should negative retry counts be rejected or normalized to zero?"
    system.check(item=1, message=question)
    (receipt,) = system.receipts()
    assert receipt["text"] == f"{question}\n\nReply in this thread with <@{BOT}> and your decision."
    assert system.slack.posts[0]["markdown_text"] == receipt["text"]
    assert "name them in the question" in system.model.runs[0]["system"]
    context = system.thread(receipt["ts"])
    assert context["requested action"].startswith("Review the result")
    assert "ask which option they mean" in context["to act"]
    assert "in their own words as the review reason" in context["to act"]

    # A new attempt needs its own review, even if its question is identical.
    system.finish(task["id"], 2, content=question)
    assert "no longer applies" in system.thread(receipt["ts"])["to act"]


def test_reply_under_an_old_review_post_can_choose_either_option(system):
    system.in_review("Handle retries", content="Reject negative counts or normalize to zero?")
    system.check(item=1, message="Reject negative counts or normalize to zero?")

    async def restore_old_receipt():
        store = proactive._ProactiveReceipts(system.db)
        receipts, version = await store.aload()
        receipt = receipts[0]
        receipt["action"] = {"name": "complete", "label": "Complete it", "effect": "marks the reviewed Task as done"}
        receipt["text"] = (
            f"Reject negative counts or normalize to zero?\n\nReply in this thread: <@{BOT}> **complete it**"
        )
        await store.asave(receipts, version)
        return receipt

    old = asyncio.run(restore_old_receipt())
    context = system.thread(old["ts"])
    assert context["original post"] == old["text"]
    assert context["requested action"].startswith("Review the result")
    assert "send it back when they request a change" in context["to act"]


def test_ten_ordinary_reviews_and_one_blocking_question_make_one_post_and_then_silence(system):
    reviews = [system.in_review(f"Write release note {number}", content="Done.") for number in range(10)]
    blocked = system.in_review("Publish the pricing page", needs_input="Which price list is approved?")
    listed = numbers(system)
    first = system.check(item=listed["Publish the pricing page"], message="The pricing page is blocked on one answer.")
    # One model run saw all eleven together and one post came out of it.
    assert tally(first, waiting=11, new=11, posted=1, passed=10, model_runs=1)
    assert first["output"]["raised"] == "Publish the pricing page"
    passed = sorted(receipt["title"] for receipt in system.receipts() if receipt["state"] == "passed")
    assert passed == [f"Write release note {number}" for number in range(10)]
    # A receipt for an item left out is small: what identifies it, and nothing of its text.
    left_out = next(receipt for receipt in system.receipts() if receipt["state"] == "passed")
    assert set(left_out) == {"key", "mark", "item_type", "item_id", "kind", "title", "state", "at"}
    shown = system.model.runs[0]["sent"]
    assert all(f'"Write release note {number}"' in shown for number in range(10))
    assert '   Its question: "Which price list is approved?"' in shown
    assert len(system.slack.posts) == 1
    assert system.slack.posts[0]["markdown_text"].endswith(f"Reply in this thread with <@{BOT}> and your answer.")
    states = {receipt["item_id"]: receipt["state"] for receipt in system.receipts()}
    assert states[blocked["id"]] == "posted" and {states[task["id"]] for task in reviews} == {"passed"}
    # Nothing changed: the next checks cost no model run and post nothing.
    for _ in range(3):
        assert tally(system.check(item=1, message="Release note 0 waits for review."), waiting=11)
    assert len(system.model.runs) == 1 and len(system.slack.posts) == 1


def test_one_upgrade_among_ordinary_proposals_is_raised_and_the_rest_stay_quiet(system):
    chores = ["Tidy the README headings", "Rename the tmp folder", "Try a new changelog format", "Add a dark logo"]
    for title in chores:
        system.propose(title)
    system.propose()
    first = system.check(item=numbers(system)[UPGRADE], message=FOUND)
    assert tally(first, waiting=5, new=5, posted=1, passed=4, model_runs=1)
    assert sorted(receipt["title"] for receipt in system.receipts() if receipt["state"] == "passed") == sorted(chores)
    # The four proposals nobody was asked about wait in the queue, unchanged, and cost nothing more.
    for _ in range(3):
        assert tally(system.check(item=1, message="x"), waiting=5)
    assert len(system.slack.posts) == 1 and len(system.model.runs) == 1


def test_a_check_that_stays_quiet_passes_over_everything_it_was_shown(system):
    system.in_review("Write release note 1", content="Done.")
    quiet = system.check(item=None)
    assert quiet["status"] == "success" and tally(quiet, waiting=1, new=1, passed=1, model_runs=1)
    assert system.slack.posts == [] and tally(system.check(item=1, message="x"), waiting=1)


def test_an_item_passed_over_is_considered_again_only_when_its_words_change(system):
    task = system.propose()
    system.check(item=None)
    assert tally(system.check(item=1, message=FOUND), waiting=1)
    # Moved or relabelled, with the same words: nothing to look at again.
    system.put(task["id"], updated_at=int(time.time()) + 30)
    assert tally(system.check(item=1, message=FOUND), waiting=1)
    # New words on a proposal nobody was asked about are a reason to look again.
    system.put(
        task["id"], brief="Upstream now pins 3.3.2 and fixes a security issue.", updated_at=int(time.time()) + 60
    )
    assert tally(system.check(item=1, message=FOUND), waiting=1, new=1, posted=1, model_runs=1)
    assert [receipt["state"] for receipt in system.receipts()] == ["posted"]


def test_an_item_kept_for_later_is_shown_at_the_next_check(system):
    system.propose()
    system.propose("Rotate the GitHub token")
    system.in_review("Write release note 1", content="Done.")
    listed = numbers(system)
    system.check(item=listed[UPGRADE], message=FOUND, later=[listed["Rotate the GitHub token"]])
    assert {receipt["title"]: receipt["state"] for receipt in system.receipts()} == {
        UPGRADE: "posted",
        "Write release note 1": "passed",
    }
    after = system.check(item=1, message="The GitHub token expires this month.")
    assert tally(after, waiting=3, new=1, posted=1, model_runs=1)
    assert '1. Task "Rotate the GitHub token"' in system.model.runs[1]["sent"]
    # The model is told what was already raised, and is never shown it as a candidate.
    assert f'- "{UPGRADE}", posted' in system.model.runs[1]["sent"]
    assert tally(system.check(item=1, message="x"), waiting=3)


def test_an_ignored_post_is_never_posted_again_and_a_new_decision_is_posted_once(system, tmp_path):
    upgrade = system.propose()
    system.check(item=1, message=FOUND)
    assert len(system.slack.posts) == 1
    # Nobody replies. Checks keep running, the Task ages, its words are edited, and the Routine proposes it again.
    for hour in range(3):
        system.put(
            upgrade["id"], brief=f"Open a pull request. Checked again, hour {hour}.", updated_at=int(time.time()) + hour
        )
        assert tally(system.check(item=1, message=FOUND), waiting=1)
    # Many newer posts follow it.
    for number in range(25):
        system.propose(f"Unrelated item {number}")
        raised = system.check(item=1, message=f"Unrelated item {number} is proposed.")
        assert tally(raised, waiting=number + 2, new=1, posted=1, model_runs=1)
    assert len(system.slack.posts) == 26
    # A restart keeps the receipts: they are in the database, not in the process.
    system = system.restart(tmp_path)
    for _ in range(3):
        assert tally(system.check(item=1, message=FOUND), waiting=26)
    upgrades = [post for post in system.slack.posts if UPGRADE in post["markdown_text"]]
    assert len(upgrades) == 1 and len(system.slack.posts) == 26 and system.model.runs == []
    # Its thread still finds its post.
    assert system.thread(system.slack.messages[0]["ts"])["item"].startswith(f'Task "{UPGRADE}"')

    # A newer target version is another decision: it is shown once, beside what was already asked.
    newer = system.propose("Upgrade to Agno 3.3.3")
    posted = system.check(item=1, message="Upstream moved to Agno 3.3.3. This replaces the 3.3.2 upgrade.")
    assert tally(posted, waiting=27, new=1, posted=1, model_runs=1)
    shown = system.model.runs[0]["sent"]
    assert '1. Task "Upgrade to Agno 3.3.3"' in shown and f'2. Task "{UPGRADE}"' not in shown
    assert "Already raised in Slack and still waiting. They are never raised again:" in shown
    assert f'- "{UPGRADE}", posted' in shown
    for _ in range(3):
        assert tally(system.check(item=1, message="x"), waiting=27)
    assert len([post for post in system.slack.posts if "3.3.3" in post["markdown_text"]]) == 1
    assert len(system.slack.posts) == 27
    assert system.receipts()[-1]["item_id"] == newer["id"]
    system.close()


def test_an_old_post_a_long_backlog_hides_from_the_listing_keeps_its_receipt(system):
    upgrade = system.propose()
    passed = system.in_review("Write release note 1", content="Done.")
    listed = numbers(system)
    system.check(item=listed[UPGRADE], message=FOUND)
    # Nobody answers for 100 days, and 501 newer proposals push both items out of the 500 rows a check lists.
    system.age(100)
    table = system.db._get_table(table_type="tasks")
    old = int(time.time()) - 100 * DAY
    with system.db.Session() as session, session.begin():
        session.execute(table.update().values(created_at=old))
        row = dict(session.execute(table.select().where(table.c.id == upgrade["id"])).first()._mapping)
        newer = [
            {**row, "id": f"newer-{number}", "title": f"Newer proposal {number}", "created_at": old + 1 + number}
            for number in range(501)
        ]
        session.execute(table.insert(), newer)
    assert upgrade["id"] not in {item["item_id"] for item in decisions(system)}
    system.check(item=None)
    # The receipt is past its age and missing from the listing. Its own Task still waits, so it stays.
    kept = {receipt["item_id"]: receipt["state"] for receipt in system.receipts()}
    assert kept[upgrade["id"]] == "posted" and kept[passed["id"]] == "passed"
    # The newer backlog clears and the old items are listed again: no model run and no second post.
    with system.db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id.like("newer-%")).values(status="done"))
    runs = len(system.model.runs)
    for _ in range(2):
        assert tally(system.check(item=1, message=FOUND), waiting=2)
    assert len(system.model.runs) == runs
    assert [post["markdown_text"] for post in system.slack.posts] == [f"{FOUND}\n\n{REPLY_LINE}"]
    # Once the Task itself stopped waiting, its old receipt goes.
    system.put(upgrade["id"], status="done")
    system.check(item=None)
    assert upgrade["id"] not in {receipt["item_id"] for receipt in system.receipts()}


def test_an_open_question_is_asked_once_whatever_attempt_asks_it_and_in_whatever_words(system):
    task = system.in_review("Write the deploy checklist", needs_input="Which staging guide?")
    system.check(item=1, message="The deploy checklist needs one answer.")
    # The Task ran again with no answer and asks in other words. It is the same open question.
    system.finish(task["id"], 2, needs_input="Can you link the staging guide?")
    for _ in range(2):
        assert tally(system.check(item=1, message="x"), waiting=1)
    assert len(system.slack.posts) == 1 and len(system.model.runs) == 1
    # A reply in the old thread answers the attempt the person saw, never the one that asks now.
    ts = system.slack.messages[0]["ts"]
    told = system.thread(ts)
    assert told["state now"] == (
        'the Task is on attempt 2, which asks: "Can you link the staging guide?". The original post was about attempt 1'
    )
    assert told["act on version"] == {"attempt": 1}
    assert told["to act"].startswith("Pass the attempt the original post was about, never the current one")
    assert "send nothing to the current attempt unless they ask for it" in told["to act"]
    # A person answered. What the Task asks next is a new question, asked once.
    system.finish(task["id"], 3, answered=1, needs_input="Which region should it cover?")
    fresh = system.check(item=1, message="The checklist has a new question.")
    assert tally(fresh, waiting=1, new=1, posted=1, model_runs=1) and len(system.slack.posts) == 2
    assert system.thread(ts)["state now"] == (
        'changed since the original post: its question was answered, and the Task now asks: "Which region should it cover?"'
    )
    assert tally(system.check(item=1, message="x"), waiting=1)


def test_a_repeated_question_targets_the_new_attempt_only_after_it_lands_in_this_thread(system):
    task = system.in_review("Write the deploy checklist", needs_input="Which staging guide?")
    system.check(item=1, message="Which staging guide?")
    ts = system.slack.messages[0]["ts"]
    system.finish(task["id"], 2, started_in=(CHANNEL_ID, ts), needs_input="Can you link the staging guide?")

    # The unanswered question keeps the original decision key. Only a result in this thread supersedes it.
    system.deliver(task["id"], 2, PERSONS_THREAD)
    assert system.thread(ts)["act on version"] == {"attempt": 1}
    system.deliver(task["id"], 2, ts)
    told = system.thread(ts)
    assert told["act on version"] == {"attempt": 2}
    assert "The result of attempt 2 is posted in this thread" in told["state now"]
    assert tally(system.check(), waiting=1)
    assert len(system.slack.posts) == 1


@pytest.mark.parametrize("root", ["question", "proposal", "recorded", "legacy"])
def test_a_delayed_reply_cannot_answer_a_question_posted_after_it(system, root):
    if root == "question":
        task = system.in_review("Write the deploy checklist", needs_input="Which guide?")
        system.check(item=1, message="Which guide?")
        ts = system.slack.messages[0]["ts"]
    else:
        task, ts = proposed_and_raised(system)
    system.finish(task["id"], 2, started_in=(CHANNEL_ID, ts), needs_input="Which region?")
    system.deliver(task["id"], 2, ts)
    second = ts.split(".")[0]
    system.slack.replies[ts][-1]["ts"] = f"{second}.000003"
    if root in ("recorded", "legacy"):
        system.check()
        assert system.receipts()[-1]["in_thread"]
        if root == "legacy":
            asyncio.run(rewrite_receipts(system, lambda receipts: receipts[-1].pop("result_ts", None)))

    def reply_at(message_ts):
        event = SimpleNamespace(channel=CHANNEL_ID, thread_ts=ts, message_ts=message_ts, proactive_thread=None)
        asyncio.run(resolve_proactive_thread(event, system.slack.ctx))
        return event.proactive_thread

    # Both replies reach AgentOS after the result. Only the second could have seen it.
    reads = system.slack.calls.count("conversations.replies")
    early = reply_at(f"{second}.000002")
    if root == "question":
        assert early["act on version"] == {"attempt": 1}
    else:
        assert "act on version" not in early
    assert reply_at(f"{second}.000004")["act on version"] == {"attempt": 2}
    if root == "recorded":
        assert system.slack.calls.count("conversations.replies") == reads


def test_a_question_nobody_raised_is_raised_once_whatever_attempt_asks_it(system):
    task = system.in_review("Write the deploy checklist", needs_input="Which staging guide?")
    assert system.check(item=None)["output"]["model_runs"] == 1 and system.receipts() == []
    # A later attempt asks it in other words. It is still the one open question, and it is still not passed over.
    system.finish(task["id"], 2, needs_input="Can you link the staging guide?")
    assert tally(system.check(item=1, message="x"), waiting=1, new=1, posted=1, model_runs=1)
    system.finish(task["id"], 3, needs_input="Where is the staging guide?")
    assert tally(system.check(item=1, message="x"), waiting=1) and len(system.slack.posts) == 1


# ----------------------------------------------------------------- the item is read again before the post


def cancel(system, task):
    system.put(task["id"], status="cancelled")


def archive_its_goal(system, task):
    system.company.archive(task["goal_id"])


def edit(system, task):
    system.put(task["id"], brief="Upgrade, and move to Python 3.13 too.", updated_at=int(time.time()) + 60)


def move_out_of_its_goal(system, task):
    system.put(task["id"], goal_id=None)


@pytest.mark.parametrize("change", [cancel, archive_its_goal, edit, move_out_of_its_goal])
def test_an_item_that_changed_while_the_model_was_choosing_is_not_posted(system, change):
    goal = system.company.create(name="SDK issues")
    task = system.propose(goal_id=goal["id"])
    system.model.meanwhile = lambda: change(system, task)
    result = system.check(item=1, message=FOUND)
    assert result["status"] == "success" and tally(result, waiting=1, new=1, dropped=1, model_runs=1)
    assert system.slack.posts == [] and system.receipts() == []
    assert "chat.postMessage" not in system.slack.calls


def test_a_retry_reads_the_item_again_too(system):
    task = system.propose()
    system.slack.refuses["chat.postMessage"] = slack_refusal("not_in_channel")
    system.check(item=1, message=FOUND)
    assert system.receipts()[0]["state"] == "unsent"
    system.slack.refuses.clear()
    cancel(system, task)
    assert tally(system.check(item=1, message=FOUND), dropped=1)
    assert system.slack.posts == [] and system.receipts() == []


def test_a_retry_that_succeeds_is_the_one_post_of_its_check(system):
    system.propose()
    system.slack.refuses["chat.postMessage"] = slack_refusal("not_in_channel")
    system.check(item=1, message=FOUND)
    system.slack.refuses.clear()
    system.in_review("Publish the pricing page", needs_input="Which price list is approved?")
    recovered = system.check(item=1, message="The pricing page is blocked on one answer.")
    # The refused post goes out. The new item waits for the next check, and no model ran.
    assert tally(recovered, waiting=2, new=1, posted=1) and recovered["output"]["raised"] == UPGRADE
    assert [post["markdown_text"] for post in system.slack.posts] == [f"{FOUND}\n\n{REPLY_LINE}"]
    following = system.check(item=1, message="The pricing page is blocked on one answer.")
    assert tally(following, waiting=2, new=1, posted=1, model_runs=1) and len(system.slack.posts) == 2


# ----------------------------------------------------------------- delivery


def test_a_worker_that_stops_after_slack_accepted_the_post_does_not_post_it_again(system, tmp_path, monkeypatch):
    system.propose()
    saves = {"count": 0}
    real = proactive._ProactiveReceipts.asave

    async def stops_after_the_post(self, receipts, version):
        saves["count"] += 1
        # The first save is the receipt at "sending". The worker is gone before the second.
        if saves["count"] == 2:
            raise asyncio.CancelledError()
        return await real(self, receipts, version)

    monkeypatch.setattr(proactive._ProactiveReceipts, "asave", stops_after_the_post)
    with pytest.raises(asyncio.CancelledError):
        system.check(item=1, message=FOUND)
    monkeypatch.setattr(proactive._ProactiveReceipts, "asave", real)
    assert len(system.slack.posts) == 1 and system.receipts()[0]["state"] == "sending"

    system = system.restart(tmp_path)
    after = system.check(item=1, message=FOUND)
    # The mark on the channel message settles it: no model run, no second post, and the thread works.
    assert after["status"] == "success" and tally(after, waiting=1)
    assert len(system.slack.posts) == 1 and "conversations.history" in system.slack.calls
    receipt = system.receipts()[0]
    assert (receipt["state"], receipt["ts"]) == ("posted", system.slack.messages[0]["ts"])
    assert system.thread(receipt["ts"])["state now"] == "still waiting, as in the original post"
    assert tally(system.check(item=1, message=FOUND), waiting=1)
    system.close()


def stop_after_the_post(system, monkeypatch):
    """One check whose worker stops after Slack took the post and before the receipt says so."""
    saves = {"count": 0}
    real = proactive._ProactiveReceipts.asave

    async def stops(self, receipts, version):
        saves["count"] += 1
        if saves["count"] == 2:
            raise asyncio.CancelledError()
        return await real(self, receipts, version)

    monkeypatch.setattr(proactive._ProactiveReceipts, "asave", stops)
    with pytest.raises(asyncio.CancelledError):
        system.check(item=1, message=FOUND)
    monkeypatch.setattr(proactive._ProactiveReceipts, "asave", real)


def test_a_search_that_runs_out_of_pages_leaves_the_post_pending_and_goes_on_later(system, monkeypatch):
    system.propose()
    stop_after_the_post(system, monkeypatch)
    # The channel is busy: the post is on the sixth page of its history, and one search reads five.
    monkeypatch.setattr(proactive, "_HISTORY_PAGES", 5)
    system.slack.pages_before = 5
    first = system.check(item=1, message=FOUND)
    assert tally(first, waiting=1)
    receipt = system.receipts()[0]
    # Unfinished is not absent: nothing is sent, and the receipt keeps where the search stopped.
    assert (receipt["state"], receipt["search_cursor"]) == ("sending", "5") and len(system.slack.posts) == 1
    assert system.slack.cursors == [None, "1", "2", "3", "4"]
    second = system.check(item=1, message=FOUND)
    assert tally(second, waiting=1) and system.slack.cursors[5:] == ["5"]
    receipt = system.receipts()[0]
    assert (receipt["state"], receipt["ts"]) == (
        "posted",
        system.slack.messages[0]["ts"],
    ) and "search_cursor" not in receipt
    assert len(system.slack.posts) == 1 and len(system.model.runs) == 1


def test_a_history_without_the_post_never_sends_it_again(system, monkeypatch):
    warned = []
    monkeypatch.setattr(proactive, "log_warning", lambda message: warned.append(message))
    system.propose()
    system.slack.refuses["chat.postMessage"] = TimeoutError("no answer")
    first = system.check(item=1, message=FOUND)
    assert first["status"] == "failed" and first["error"] == (
        "Slack did not confirm the post to #agentos (C0AGENTOS): no answer"
    )
    system.slack.refuses.clear()
    sends = system.slack.calls.count("chat.postMessage")
    # Each check reads the channel to its end, and the post is not there. That shows nothing: Slack may
    # show it later. The receipt waits and the decision stays quiet.
    for _ in range(3):
        assert tally(system.check(item=1, message="x"), waiting=1)
    receipt = system.receipts()[0]
    assert receipt["state"] == "sending" and "search_cursor" not in receipt
    assert receipt["error"] == "Slack did not confirm it, and it is not in the channel"
    assert system.slack.calls.count("chat.postMessage") == sends and system.slack.posts == []
    assert system.slack.calls.count("conversations.history") == 3 and len(system.model.runs) == 1
    assert len([message for message in warned if "so it is not sent again" in message]) == 1
    # A day on the channel is not searched for it any more. Nothing is sent then either.
    system.age(2)
    assert tally(system.check(item=1, message="x"), waiting=1)
    assert system.slack.calls.count("conversations.history") == 3 and system.slack.posts == []


def test_a_search_out_of_pages_goes_on_at_the_next_check(system, monkeypatch):
    system.propose()
    system.slack.refuses["chat.postMessage"] = TimeoutError("no answer")
    system.check(item=1, message=FOUND)
    system.slack.refuses.clear()
    monkeypatch.setattr(proactive, "_HISTORY_PAGES", 2)
    system.slack.pages_before = 3
    for _ in range(3):
        assert tally(system.check(item=1, message="x"), waiting=1) and system.slack.posts == []
    # Two pages a check, to the end, and from the newest page again.
    assert system.slack.cursors == [None, "1", "2", "3", None, "1"]


def test_a_post_that_may_be_in_slack_is_not_sent_again_while_the_channel_cannot_be_read(system, monkeypatch):
    warned = []
    monkeypatch.setattr(proactive, "log_warning", lambda message: warned.append(message))
    system.propose()
    system.slack.refuses["chat.postMessage"] = TimeoutError("no answer")
    system.check(item=1, message=FOUND)
    system.slack.refuses = {"conversations.history": slack_refusal("missing_scope")}
    for _ in range(3):
        assert tally(system.check(item=1, message=FOUND), waiting=1)
    assert system.slack.posts == [] and system.receipts()[0]["state"] == "sending"
    # Said once, not at every check.
    assert len([message for message in warned if "may or may not be in Slack" in message]) == 1


def test_a_post_slack_refuses_fails_the_check_and_is_sent_once_slack_takes_it(system):
    system.propose()
    system.slack.refuses["chat.postMessage"] = slack_refusal("not_in_channel")
    result = system.check(item=1, message=FOUND)
    assert result["status"] == "failed"
    assert result["error"] == "Slack refused the post to #agentos (C0AGENTOS): not_in_channel"
    assert system.receipts()[0]["state"] == "unsent" and system.slack.posts == []
    system.slack.refuses.clear()
    assert tally(system.check(item=1, message="x"), waiting=1, posted=1)
    assert tally(system.check(item=1, message="x"), waiting=1) and len(system.slack.posts) == 1


def test_an_answer_that_cannot_be_read_posts_nothing_and_records_nothing(system):
    system.propose()
    for answer in ("I would raise the upgrade.", json.dumps({"item": 7, "message": "Never posted.", "later": []})):
        result = system.check(answer=answer)
        # The schedule's run record names the failure and holds none of the answer.
        assert result["status"] == "failed" and result["error"] == "the check's answer could not be read"
        assert result["run_id"] and result["input"] is None
    assert system.slack.posts == [] and system.receipts() == []
    # The answer may come with words around it.
    worded = "Here is my choice:\n```json\n" + json.dumps({"item": 1, "message": FOUND, "later": []}) + "\n```"
    assert system.check(answer=worded)["output"]["posted"] == 1


def test_only_one_check_works_at_a_time(system):
    system.propose()
    lease = asyncio.run(proactive._ProactiveReceipts(system.db).aclaim())
    held = system.check(item=1, message=FOUND)
    assert held["status"] == "success" and held["output"] == {"skipped": "another check is running"}
    assert system.model.runs == []
    asyncio.run(proactive._ProactiveReceipts(system.db).arelease(lease))
    assert system.check(item=1, message=FOUND)["output"]["posted"] == 1


def test_a_post_outlives_its_item_and_a_passed_receipt_goes_with_its_item(system):
    upgrade = system.propose()
    note = system.in_review("Write release note 1", content="Done.")
    system.check(item=numbers(system)[UPGRADE], message=FOUND)
    system.put(upgrade["id"], status="ready")
    system.put(note["id"], status="done")
    system.propose("Rotate the GitHub token")
    system.check(item=None)
    # A late reply still finds its post. The review that is done was read, and its receipt is gone.
    assert {receipt["title"]: receipt["state"] for receipt in system.receipts()} == {
        UPGRADE: "posted",
        "Rotate the GitHub token": "passed",
    }
    system.age(91)
    system.check(item=None)
    # The post is old and its Task no longer waits as posted. The token proposal still waits and keeps its receipt.
    assert [receipt["title"] for receipt in system.receipts()] == ["Rotate the GitHub token"]


def test_thousands_of_posts_fit_in_the_receipts(system):
    system.in_review("Publish the pricing page", needs_input="Which price list is approved? " + "Details. " * 100)
    system.check(item=1, message="The pricing page is blocked on one answer. " * 5)
    made = system.receipts()[0]
    assert len(json.dumps(made)) < 1200

    async def fill():
        store = proactive._ProactiveReceipts(system.db)
        receipts, version = await store.aload()
        receipts += [{**made, "id": f"receipt-{number}", "key": f"task:{number}:proposed"} for number in range(3000)]
        await store.asave(receipts, version)

    asyncio.run(fill())
    assert len(system.receipts()) == 3001


def test_a_check_reads_the_whole_company_where_users_are_isolated_and_permissions_checked(tmp_path):
    system = System(
        tmp_path, user_isolation=True, authorization=Authorization(verification_keys=[SECRET], algorithm="HS256")
    )
    # Startup creates the schedule, and with it the table the Task list reads.
    ensure(system)
    system.propose(user_id="alice@example.com")
    result = system.check(item=1, message=FOUND)
    run = system.model.runs[0]
    system.close()
    # The channel is the audience: a Task one person owns is posted there.
    assert result["status"] == "success" and result["output"]["posted"] == 1
    assert UPGRADE in run["sent"] and run["offered"] == set()


# ----------------------------------------------------------------- a reply in the thread


def test_a_reply_is_given_its_proactive_thread_and_the_version_to_act_on(system):
    task = system.propose()
    system.check(item=1, message=FOUND)
    ts = system.slack.messages[0]["ts"]
    told = system.thread(ts)
    assert told["original post"] == f"{FOUND}\n\n{REPLY_LINE}"
    assert told["item"] == f'Task "{UPGRADE}" (ID {task["id"]}) under Goal "AgentOS maintenance"'
    assert (
        told["requested action"] == "Start it: a reply that asks for it accepts the proposed Task and starts the work"
    )
    assert told["state now"] == "still waiting, as in the original post" and told["act on version"] == {
        "updated_at": None
    }
    assert "as failed_attempt with a retry" in told["to act"] and told["item id"] == task["id"]
    # Another thread, another channel and a thread from before the posts are no proactive thread.
    assert system.thread(f"{int(time.time()) - DAY}.000001") is None and system.thread(ts, channel="C0OTHER") is None


def test_a_stale_reply_is_told_to_change_nothing(system):
    task = system.propose()
    system.check(item=1, message=FOUND)
    # Someone edited the Task after the post: the person replying saw other words.
    system.put(task["id"], brief="Upgrade and also move to Python 3.13.", updated_at=1796500000)
    ts = system.slack.messages[0]["ts"]
    edited = system.thread(ts)
    assert edited["state now"] == "edited since the original post; its updated_at is now 1796500000"
    # The first reply is shown the new words. A confirmation after that acts on the version it was shown.
    assert "When it has not, show it and ask them to confirm." in edited["to act"]
    assert "When it has and they confirm, do the requested action with the current version." in edited["to act"]
    assert edited["current version"] == {"updated_at": 1796500000} and "act on version" not in edited
    # The requested action was done, here or elsewhere: it is not done twice, and the thread stays a conversation.
    system.put(task["id"], status="ready")
    taken = system.thread(ts)
    assert taken["state now"] == "changed since the original post: its status is now ready"
    assert taken["to act"].startswith(
        "The requested action no longer applies. Do not do it because of the original post"
    )
    assert "Anything else the person asks about this item is an ordinary request" in taken["to act"]
    system.put(task["id"], deleted_at=1796500100)
    assert system.thread(ts)["state now"] == (
        "changed since the original post: it no longer exists, or it was archived"
    )


# ----------------------------------------------------------------- a result posted in a thread

# A thread in the proactive channel that a person started with a message to Super Agent.
PERSONS_THREAD = "1796400000.000100"


def test_a_result_posted_in_a_thread_of_the_channel_is_not_raised_again(system):
    task = system.propose("Draft the release notes")
    system.finish(task["id"], 1, started_in=(CHANNEL_ID, PERSONS_THREAD), content="The notes are drafted.")
    system.deliver(task["id"], 1, PERSONS_THREAD)
    result = system.check(item=1, message="The notes are drafted. Accept them?")
    # The review was asked where its result is: no model run and no second post.
    assert tally(result, waiting=1) and system.slack.posts == [] and system.model.runs == []
    (receipt,) = system.receipts()
    assert (receipt["state"], receipt["in_thread"], receipt["ts"]) == ("posted", True, PERSONS_THREAD)
    assert (receipt["key"], receipt["channel_id"]) == (f"task:{task['id']}:in_review:1", CHANNEL_ID)
    # The receipt answers every later check, so the thread is read once.
    read = system.slack.calls.count("conversations.replies")
    assert tally(system.check(item=1, message="Accept them?"), waiting=1) and system.slack.posts == []
    assert system.slack.calls.count("conversations.replies") == read == 1
    # The thread was started by a person, so a reply in it is an ordinary turn of that conversation.
    assert system.thread(PERSONS_THREAD) is None


def test_the_next_attempt_in_the_same_thread_is_not_raised_either(system):
    task = system.propose("Draft the release notes")
    system.finish(task["id"], 1, started_in=(CHANNEL_ID, PERSONS_THREAD), content="The notes are drafted.")
    system.deliver(task["id"], 1, PERSONS_THREAD)
    system.check(item=1, message="Accept them?")
    # The person asked for another change in the thread, and the second attempt reported back there.
    system.finish(task["id"], 2, started_in=(CHANNEL_ID, PERSONS_THREAD), content="The notes name the fix.")
    system.deliver(task["id"], 2, PERSONS_THREAD)
    assert tally(system.check(item=1, message="Accept them?"), waiting=1) and system.slack.posts == []
    assert [receipt["key"] for receipt in system.receipts()][-1] == f"task:{task['id']}:in_review:2"


@pytest.mark.parametrize("channel", ["D0ALICE", "C0OTHER"], ids=["direct-message", "another-channel"])
def test_a_result_posted_outside_the_channel_is_still_the_checks_to_raise(system, channel):
    task = system.propose("Draft the release notes")
    system.finish(task["id"], 1, started_in=(channel, PERSONS_THREAD), content="The notes are drafted.")
    system.deliver(task["id"], 1, PERSONS_THREAD)
    result = system.check(item=1, message="The notes are drafted. Accept them?")
    assert tally(result, waiting=1, new=1, posted=1, model_runs=1)
    assert "thread_ts" not in system.slack.posts[0] and "conversations.replies" not in system.slack.calls


@pytest.mark.parametrize("unreadable", [False, True], ids=["not-posted", "thread-unreadable"])
def test_a_result_on_its_way_to_its_thread_waits_and_one_that_never_came_is_raised(system, unreadable):
    task = system.propose("Draft the release notes")
    system.finish(task["id"], 1, started_in=(CHANNEL_ID, PERSONS_THREAD), content="The notes are drafted.")
    if unreadable:
        system.slack.refuses["conversations.replies"] = slack_refusal("ratelimited")
    system.put(task["id"], updated_at=int(time.time()))
    # The attempt just ended: its result may be posted in the thread any second, so nothing is raised or recorded.
    assert tally(system.check(item=1, message="Accept them?"), waiting=1) and system.slack.posts == []
    assert system.receipts() == [] and system.model.runs == []
    # Delivery was refused or gave up: the review is the check's to raise, as for a Task with no thread.
    system.age_attempt(task["id"])
    result = system.check(item=1, message="The notes are drafted. Accept them?")
    assert tally(result, waiting=1, new=1, posted=1, model_runs=1)


def test_a_reply_under_a_post_acts_on_the_result_posted_in_its_thread(system):
    task = system.propose()
    system.check(item=1, message=FOUND)
    ts = system.slack.messages[0]["ts"]
    # The proposal was accepted elsewhere and its attempt ended. Nothing of that is in the thread yet.
    system.finish(task["id"], 1, content="Opened PR #41.")
    assert "no longer applies" in system.thread(ts)["to act"]
    system.deliver(task["id"], 1, ts)
    told = system.thread(ts)
    # The person replies under the result, so the reply reviews that attempt.
    assert told["original post"] == f"{FOUND}\n\n{REPLY_LINE}" and told["item id"] == task["id"]
    assert told["requested action"].startswith("Review the result") and told["act on version"] == {"attempt": 1}
    assert told["state now"] == (
        "changed since the original post: its work is finished and waits for review. The result of attempt 1 "
        "is posted in this thread, and the requested action is about that result"
    )
    assert "Complete the reviewed run when they accept its result" in told["to act"]
    # A result of an earlier attempt in the thread says nothing about the attempt the Task waits on now.
    system.finish(task["id"], 2, content="Opened PR #42.")
    assert "no longer applies" in system.thread(ts)["to act"]


def test_a_reply_under_a_post_retries_the_failure_posted_in_its_thread(system):
    task = system.propose()
    system.check(item=1, message=FOUND)
    ts = system.slack.messages[0]["ts"]
    system.finish(task["id"], 1, content="The sandbox could not start.")
    system.put(task["id"], result={"status": "ERROR", "content": "The sandbox could not start."})
    system.deliver(task["id"], 1, ts)
    told = system.thread(ts)
    assert told["requested action"].startswith("Retry it") and told["failed attempt"] == 1
    assert "as failed_attempt with a retry" in told["to act"]


def test_a_result_the_check_recorded_in_a_posts_thread_needs_no_read_at_a_reply(system):
    task = system.propose()
    system.check(item=1, message=FOUND)
    ts = system.slack.messages[0]["ts"]
    # A reply under the proposal started the Task, and its result was posted back in that thread.
    system.finish(task["id"], 1, started_in=(CHANNEL_ID, ts), content="Opened PR #41.")
    system.deliver(task["id"], 1, ts)
    assert tally(system.check(item=1, message="Accept it?"), waiting=1) and len(system.slack.posts) == 1
    proposal, review = system.receipts()
    assert (proposal["kind"], review["kind"], review["in_thread"], review["ts"]) == ("proposed", "in_review", True, ts)
    read = system.slack.calls.count("conversations.replies")
    told = system.thread(ts)
    assert system.slack.calls.count("conversations.replies") == read
    # The post at the top stays the original post, and the reply reviews the result under it.
    assert told["original post"] == proposal["text"] and told["requested action"].startswith("Review the result")
    assert told["act on version"] == {"attempt": 1}


# ----------------------------------------------------------------- a result no thread started

REPLY_TO_REVIEW = f"Reply in this thread with <@{BOT}> to accept or request changes."


def proposed_and_raised(system):
    """A Task that Super Agent proposed in the channel, and the timestamp of that post."""
    task = system.propose()
    system.check(item=1, message=FOUND)
    return task, system.slack.messages[-1]["ts"]


def test_an_unanswered_question_receipt_does_not_confirm_a_later_attempt(system):
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, needs_input="Which guide?")
    assert len(system.sweep()) == 1
    system.check()
    assert system.receipts()[-1]["version"] == {"attempt": 1}

    # No answer yet, so the question keeps its decision key across the retry.
    system.finish(task["id"], 2, needs_input="Which staging guide?")
    assert "act on version" not in system.thread(ts)
    assert len(system.sweep()) == 2
    assert system.thread(ts)["act on version"] == {"attempt": 2}


def test_a_task_deleted_while_reading_the_proposal_thread_is_not_broadcast(system, monkeypatch):
    task, _ = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Review this patch.")
    read = system.slack.conversations_replies

    async def delete_during_read(**kwargs):
        response = await read(**kwargs)
        system.company.archive_task(task["id"])
        return response

    monkeypatch.setattr(system.slack, "conversations_replies", delete_during_read)
    posts = system.sweep()
    assert system.db.get_task(task["id"]) is None
    assert posts == []


def test_a_changed_task_is_checked_again_on_the_next_sweep(system):
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Review this patch.")
    delivery = system.delivery()
    row = system.db.get_task(task["id"])
    system.put(task["id"], title="Updated title")

    assert not asyncio.run(delivery._deliver(row, row["created_at"]))
    assert not system.slack.replies.get(ts)
    asyncio.run(delivery.sweep())
    (reply,) = system.slack.replies[ts]
    assert "Updated title" in reply["sent"]["markdown_text"]


def test_a_result_delivered_while_the_model_is_choosing_skips_the_fallback(system):
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Review this patch.")
    system.age_attempt(task["id"])
    judge, _ = proactive._judge(system.os)
    judge.model.meanwhile = lambda: system.deliver(task["id"], 1, ts)

    result = system.check(item=1, message="Review this patch?")
    assert len(system.slack.replies[ts]) == 1
    assert tally(result, waiting=1, new=1, model_runs=1)
    assert len(system.slack.posts) == 1
    _, review = system.receipts()
    assert (review["state"], review["in_thread"], review["ts"]) == ("posted", True, ts)
    assert tally(system.check(), waiting=1)


def test_a_refused_fallback_is_not_retried_after_thread_delivery(system):
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Review this patch.")
    system.age_attempt(task["id"])
    system.slack.refuses["chat.postMessage"] = slack_refusal("ratelimited")
    system.check(item=1, message="Review this patch?")
    assert system.receipts()[-1]["state"] == "unsent"

    system.slack.refuses.clear()
    assert system.sweep()[0]["thread_ts"] == ts
    assert tally(system.check(), waiting=1)
    assert system.receipts()[-1]["in_thread"] and len(system.slack.posts) == 1
    assert tally(system.check(), waiting=1)


def test_a_fallback_with_a_lost_acknowledgement_prevents_a_second_delivery(system):
    task, _ = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Review this patch.")
    system.age_attempt(task["id"])
    system.slack.fails_after_taking = TimeoutError("lost acknowledgement")
    system.check(item=1, message="Review this patch?")
    assert len(system.slack.posts) == 2 and system.receipts()[-1]["state"] == "sending"
    assert system.sweep() == []
    system.check()
    assert system.receipts()[-1]["state"] == "posted" and system.sweep() == []


@pytest.mark.parametrize("channel", [CHANNEL_ID, "D0ALICE", "C0OTHER"])
def test_a_late_origin_reply_skips_only_a_fallback_in_its_own_channel(system, channel):
    from tests.unit.os.interfaces.test_slack_company import _save_turn

    task = system.propose()
    system.finish(task["id"], 1, started_in=(channel, PERSONS_THREAD), content="Review this patch.")
    system.age_attempt(task["id"])
    message_ts = "1796400001.000200"
    session_id = f"{system.os._manager.config.id}:{channel}:{PERSONS_THREAD}"
    _save_turn(system.db, "slack-run", "U_ALICE", session_id=session_id, message_ts=message_ts)
    system.slack.replies[PERSONS_THREAD] = [{"ts": message_ts, "user": "U_ALICE"}]
    assert system.check(item=1, message="Review this patch?")["output"]["posted"] == 1
    assert [post["channel"] for post in system.sweep()] == ([] if channel == CHANNEL_ID else [channel])


def test_a_legacy_slack_session_never_redirects_its_result_to_a_proposal(system):
    from tests.unit.os.interfaces.test_slack_company import _save_turn

    task, _ = proposed_and_raised(system)
    system.finish(task["id"], 1, started_in=("D0ALICE", PERSONS_THREAD), content="Review this patch.")
    history = system.db.get_task(task["id"])["transitions"]
    session_id = f"{system.os._manager.config.id}:{PERSONS_THREAD}"
    history[0]["requested_from"]["session_id"] = session_id
    system.put(task["id"], transitions=history, updated_at=int(time.time()))
    _save_turn(system.db, "slack-run", "U_ALICE", session_id=session_id, message_ts="1796400001.000200")
    assert system.sweep() == []
    # There is no addressable thread to wait for.
    assert system.check(item=1, message="Review this patch?")["output"]["posted"] == 1


@pytest.mark.parametrize("old_receipt", [False, True])
@pytest.mark.parametrize("same_bot", [False, True])
def test_only_the_proposal_author_can_reply_after_a_token_change(system, old_receipt, same_bot):
    task, ts = proposed_and_raised(system)
    assert system.receipts()[0]["bot_user_id"] == BOT
    if old_receipt:
        asyncio.run(rewrite_receipts(system, lambda receipts: receipts[0].pop("bot_user_id")))
    system.finish(task["id"], 1, content="Review this patch.")
    system.slack.ctx.token = "xoxb-replacement"
    if not same_bot:
        system.slack.bot_user_id = "U_REPLACEMENT"
    posts = system.sweep(token=system.slack.ctx.token)
    assert [post["thread_ts"] for post in posts] == ([ts] if same_bot else [])


def test_untagged_followup_under_a_task_result_uses_the_attempt_that_just_finished(system):
    from unittest.mock import AsyncMock, patch

    from agno.os.interfaces.slack.executor import PROACTIVE_THREAD_DEPENDENCY, _slack_dependencies
    from agno.os.interfaces.slack.handlers import handle_message
    from tests.unit.os.interfaces.conftest import make_async_client_mock, make_ctx, make_event_body

    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 2, content="Updated the patch.")
    (post,) = system.sweep()
    result_ts = system.slack.replies[ts][-1]["ts"]
    reply_ts = f"{int(result_ts.split('.')[0]) + 1}.000001"
    assert tally(system.check(item=1, message="Accept it?"), waiting=1)
    ctx = make_ctx(agent=None, team=system.os.manager, reply_to_thread_after_mention=True)
    ctx.bot_user_id, ctx.company = BOT, CompanyBridge(system.os)
    client = make_async_client_mock()
    client.conversations_replies.return_value = {
        "messages": [
            {"user": BOT, "ts": ts, "text": FOUND},
            {"user": BOT, "ts": result_ts, "text": post["markdown_text"]},
        ]
    }
    body = make_event_body(
        text="I accept the result", channel=CHANNEL_ID, channel_type="channel", thread_ts=ts, ts=reply_ts
    )
    with patch("agno.os.interfaces.slack.handlers.executor.run_event", new_callable=AsyncMock) as run:
        asyncio.run(handle_message(body, client, ctx))
    run.assert_awaited_once()
    event = run.await_args.args[0]
    assert "Updated the patch." in event.thread_context[-1]["text"]
    told = _slack_dependencies(event, ctx)[PROACTIVE_THREAD_DEPENDENCY]
    assert told["item id"] == task["id"] and told["act on version"] == {"attempt": 2}
    assert told["requested action"].startswith("Review the result")


def test_late_proposal_delivery_does_not_repeat_a_review_already_raised_in_the_channel(system):
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Opened PR #41.")
    system.age_attempt(task["id"])
    assert tally(system.check(item=1, message="Review the patch?"), waiting=1, new=1, posted=1, model_runs=1)
    # After a restart, the sweep sees the same attempt as the fallback post.
    assert system.sweep() == []
    # The next attempt still belongs under the original proposal.
    system.finish(task["id"], 2, content="Updated the patch.")
    assert system.sweep()[0]["thread_ts"] == ts


def test_a_result_no_thread_started_is_posted_once_under_the_post_that_proposed_its_task(system):
    task, ts = proposed_and_raised(system)
    # A Routine's policy or a person in AgentOS accepted and started it: the attempt names no conversation.
    system.finish(task["id"], 1, content="Opened PR #41.")
    assert system.sweep() == system.sweep() and len(system.sweep()) == 1
    (post,) = system.sweep()
    assert (post["channel"], post["thread_ts"]) == (CHANNEL_ID, ts)
    assert post["reply_broadcast"] is True
    assert post["metadata"] == {
        "event_type": "agno_task_result",
        "event_payload": {"task_id": task["id"], "attempt": 1},
    }
    assert post["markdown_text"] == (f"**Ready for review · {UPGRADE}**\n\nOpened PR #41.\n\n{REPLY_TO_REVIEW}")
    # The review was asked in that thread: the check raises no second post, now or later.
    assert tally(system.check(item=1, message="Accept it?"), waiting=1) and len(system.slack.posts) == 1
    assert tally(system.check(item=1, message="Accept it?"), waiting=1) and system.model.runs[1:] == []
    proposal, review = system.receipts()
    assert (review["kind"], review["in_thread"], review["ts"]) == ("in_review", True, ts)
    # A reply under the post reviews the attempt whose result is above it.
    told = system.thread(ts)
    assert told["original post"] == proposal["text"] and told["requested action"].startswith("Review the result")
    assert told["act on version"] == {"attempt": 1}


@pytest.mark.parametrize(
    "result, became, reply, action, version",
    [
        ({"status": "ERROR", "content": "The sandbox could not start."}, "Failed", "retry it", "Retry it", "failed"),
        (
            {"status": "COMPLETED", "content": "Which region?", "needs_input": "Which region?"},
            "Needs your input",
            "answer it",
            "Answer and retry",
            "attempt",
        ),
    ],
    ids=["failed", "question"],
)
def test_a_reply_under_the_proposal_gets_the_action_that_fits_the_task_now(
    system, result, became, reply, action, version
):
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 2, content="unused")
    system.put(task["id"], result=result)
    (post,) = system.sweep()
    assert post["markdown_text"].startswith(f"**{became} · {UPGRADE}**") and post["thread_ts"] == ts
    assert post["reply_broadcast"] is True
    assert f"Reply in this thread with <@{BOT}> to {reply}" in post["markdown_text"]
    told = system.thread(ts)
    # The action is for the attempt whose result is in the thread, never the proposal's "start it".
    assert told["requested action"].startswith(action) and told["act on version"] == {"attempt": 2}
    assert told.get("failed attempt") == (2 if version == "failed" else None)
    assert "The result of attempt 2 is posted in this thread" in told["state now"]
    assert "do it with the tool for it and pass this version" in told["to act"]


def no_post(system, task):
    asyncio.run(rewrite_receipts(system, lambda receipts: receipts.clear()))


def delivery_unsure(system, task):
    asyncio.run(rewrite_receipts(system, lambda receipts: receipts[0].update(state="sending")))


def another_channel(system, task):
    system.slack.channels.append({"id": "C0OTHER", "name": "other", "is_member": True})
    system.os._manager.config.proactive = Proactive(channel="#other")


def bot_removed_from_the_channel(system, task):
    system.slack.channels[0]["is_member"] = False
    system.os._proactive_destination = None


def proactive_off(system, task):
    system.os._manager.config.proactive = None


def delete(system, task):
    system.put(task["id"], deleted_at=int(time.time()))


def goal_archived(system, task):
    # As stored: a Goal is archived through AgentOS only once its Tasks are closed.
    table = system.db._get_table(table_type="goals")
    with system.db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id == task["goal_id"]).values(deleted_at=int(time.time())))


async def rewrite_receipts(system, change):
    store = proactive._ProactiveReceipts(system.db)
    receipts, version = await store.aload()
    change(receipts)
    await store.asave(receipts, version)
    return receipts


@pytest.mark.parametrize(
    "change",
    [
        no_post,
        delivery_unsure,
        another_channel,
        bot_removed_from_the_channel,
        proactive_off,
        goal_archived,
        move_out_of_its_goal,
        delete,
    ],
)
def test_nothing_is_posted_under_a_proposal_unless_the_place_is_right_now(system, change):
    goal = system.company.create(name="SDK issues")
    task = system.propose(goal_id=goal["id"])
    system.check(item=1, message=FOUND)
    system.finish(task["id"], 1, content="Opened PR #41.")
    assert asyncio.run(proactive._aproposal_thread(system.os, system.db.get_task(task["id"]))) is not None
    change(system, task)
    assert system.sweep() == []
    # The same answer for the Task as it was read before the change: a deleted Task is not read at all.
    stored = system.db.get_task(task["id"])
    assert stored is None or asyncio.run(proactive._aproposal_thread(system.os, stored)) is None


def test_a_task_its_project_stops_gets_no_result_under_its_proposal(system):
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    task = system.propose("Rewrite the quickstart", project_id=project["id"])
    set_project(system, project["id"], "active")
    system.check(item=1, message=FOUND)
    system.finish(task["id"], 1, content="Rewritten.")
    set_project(system, project["id"], "cancelled")
    assert system.sweep() == []


def test_a_project_cancelled_while_reading_the_proposal_thread_prevents_the_broadcast(system, monkeypatch):
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    task = system.propose("Rewrite the quickstart", project_id=project["id"])
    set_project(system, project["id"], "active")
    system.check(item=1, message=FOUND)
    system.finish(task["id"], 1, content="Rewritten.")
    read = system.slack.conversations_replies

    async def cancel_during_read(**kwargs):
        response = await read(**kwargs)
        set_project(system, project["id"], "cancelled")
        return response

    monkeypatch.setattr(system.slack, "conversations_replies", cancel_during_read)
    posts = system.sweep()
    assert system.db.get_project(project["id"])["status"] == "cancelled"
    assert posts == []


def test_only_the_bot_that_wrote_the_proposal_posts_under_it(system):
    task, _ = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Opened PR #41.")
    assert system.sweep(token="xoxb-another-bot") == []
    assert len(system.sweep()) == 1


@pytest.mark.parametrize("status", ["done", "cancelled", "stopped"])
def test_a_proposal_result_without_a_decision_stays_in_the_thread(system, status):
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, status="CANCELLED" if status == "stopped" else "COMPLETED")
    if status != "stopped":
        system.put(task["id"], status=status)
    (post,) = system.sweep()
    assert post["thread_ts"] == ts and not post.get("reply_broadcast")


def test_only_the_selected_interfaces_delivery_loop_answers_a_proposal(system):
    other = FakeSlack(system.os.manager, prefix="/other")
    other.ctx.company = CompanyBridge(system.os)
    system.os.interfaces.insert(0, other)
    system.os._manager.config.proactive = Proactive(interface="/slack")
    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Review this patch.")
    selected, unselected = system.delivery(), system.delivery()
    selected.ctx.users = {"U1": "alice"}
    unselected.ctx.users = {"U1": "bob"}
    unselected.company = unselected.ctx.company = other.ctx.company

    async def overlap():
        await asyncio.gather(unselected.sweep(), selected.sweep())

    asyncio.run(overlap())
    assert len(system.slack.replies[ts]) == 1
    # Only the owner even checks the thread for a prior delivery.
    assert system.slack.calls.count("conversations.replies") == 1


@pytest.mark.parametrize("method", ["auth.test", "conversations.list"])
def test_a_failed_destination_lookup_is_shared_and_retried_after_backoff(system, monkeypatch, method):
    from agno.os.interfaces.slack import delivery

    first, first_ts = proposed_and_raised(system)
    second, second_ts = proposed_and_raised(system)
    assert first_ts != second_ts
    for task in (first, second):
        system.finish(task["id"], 1, content="Ready.")
    unrelated = system.in_review("No Slack proposal")
    system.os._proactive_destination = None
    system.slack.calls.clear()
    system.slack.refuses[method] = TimeoutError("unavailable")
    worker = system.delivery()
    asyncio.run(worker.sweep())
    assert system.slack.calls.count(method) == 1 and not system.slack.replies
    assert len(worker._retry) == 2 and (unrelated["id"], 1) in worker._done
    system.slack.refuses.clear()
    asyncio.run(worker.sweep())
    assert system.slack.calls.count(method) == 1
    later = SimpleNamespace(time=time.time, monotonic=lambda: time.monotonic() + 60)
    monkeypatch.setattr(proactive, "time", later)
    monkeypatch.setattr(delivery, "time", later)
    asyncio.run(worker.sweep())
    assert set(system.slack.replies) == {first_ts, second_ts}
    assert not worker._retry and system.slack.calls.count(method) == 2


def test_a_rate_limited_destination_lookup_never_uses_up_the_retry_limit(system, monkeypatch):
    from agno.os.interfaces.slack import delivery

    task, ts = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Ready.")
    system.os._proactive_destination = None
    system.slack.refuses["auth.test"] = slack_refusal("ratelimited")
    offset = [0.0]
    later = SimpleNamespace(time=time.time, monotonic=lambda: time.monotonic() + offset[0])
    monkeypatch.setattr(proactive, "time", later)
    monkeypatch.setattr(delivery, "time", later)
    worker = system.delivery()
    # Past every backoff and the shared lookup's retry time, so each sweep asks Slack again.
    for _ in range(delivery._RETRY_LIMIT + 2):
        asyncio.run(worker.sweep())
        offset[0] += delivery._RETRY_MAX + 10
    assert (task["id"], 1) not in worker._done and worker._retry[(task["id"], 1)][2] == 0
    assert not system.slack.replies.get(ts)
    system.slack.refuses.clear()
    asyncio.run(worker.sweep())
    assert len(system.slack.replies[ts]) == 1 and not worker._retry


def test_an_edit_does_not_restart_the_delivery_window(system):
    task, _ = proposed_and_raised(system)
    system.finish(task["id"], 1, content="Review this patch.")
    system.age_attempt(task["id"])
    system.put(task["id"], title="Edited title", updated_at=int(time.time()))
    assert system.check(item=1, message="Review the patch?")["output"]["posted"] == 1


def test_a_result_started_from_a_thread_is_not_posted_under_the_proposal_too(system):
    task, ts = proposed_and_raised(system)
    # The attempt names a Slack thread, so that thread is its one place, also when nothing may be posted there.
    system.finish(task["id"], 1, started_in=("D0ALICE", PERSONS_THREAD), content="Opened PR #41.")
    assert system.sweep() == []


def test_a_broadcast_result_keeps_markdown_quotes_and_code_verbatim(system):
    task, ts = proposed_and_raised(system)
    content = "> Review this line.\n\n```python\na -> b\nif x < y:\n    return x\n```"
    system.finish(task["id"], 1, content=content)
    (post,) = system.sweep()
    assert post["thread_ts"] == ts and post["reply_broadcast"] is True
    assert post["markdown_text"] == f"**Ready for review · {UPGRADE}**\n\n{content}\n\n{REPLY_TO_REVIEW}"


def test_nothing_a_worker_wrote_notifies_the_channel_from_under_a_proposal(system):
    task = system.propose("Upgrade <!channel> now")
    system.check(item=1, message=FOUND)
    # Taking one token out can leave another behind: that one goes too.
    system.finish(task["id"], 1, content="Done <@U0ALICE>, cc @here and <<!x>!channel>.")
    (post,) = system.sweep()
    text = post["markdown_text"]
    assert text.startswith("**Ready for review · Upgrade  now**") and "Done , cc here and ." in text
    # The reply line is AgentOS' own, and still names Super Agent.
    assert text.count("<") == 1 and REPLY_TO_REVIEW in text


def test_a_result_on_its_way_under_a_proposal_waits_and_a_task_with_no_thread_never_does(system):
    task, ts = proposed_and_raised(system)
    other = system.propose("Draft the release notes")
    just_now = int(time.time())
    system.finish(task["id"], 1, content="Opened PR #41.")
    system.finish(other["id"], 1, content="The notes are drafted.")
    system.put(task["id"], updated_at=just_now)
    system.put(other["id"], updated_at=just_now)
    # The first Task has a thread for its result, which may be posted any second: only it waits.
    result = system.check(item=1, message="The notes are drafted. Accept them?")
    assert tally(result, waiting=2, new=1, posted=1, model_runs=1)
    assert "Draft the release notes" in system.model.runs[-1]["sent"] and UPGRADE not in system.model.runs[-1]["sent"]
    assert result["output"]["raised"] == "Draft the release notes"
    # Delivery never posted it, so it is raised as a Task with no thread is.
    system.age_attempt(task["id"])
    result = system.check(item=1, message="The upgrade is ready. Accept it?")
    assert tally(result, waiting=2, new=1, posted=1, model_runs=1) and result["output"]["raised"] == UPGRADE


def test_the_instructions_name_the_context_slack_gives_a_thread_reply(system):
    from agno.os.interfaces.slack.executor import PROACTIVE_THREAD_DEPENDENCY

    resolve(system)
    said = instructions(system)
    assert PROACTIVE_THREAD_DEPENDENCY == "Slack proactive thread" and f'"{PROACTIVE_THREAD_DEPENDENCY}"' in said
    assert "On a schedule (*/15 * * * *, UTC)" in said and "AgentOS posts them to the Slack channel #agentos" in said


# ----------------------------------------------------------------- found in review


def test_a_task_whose_project_waits_for_approval_is_not_raised_before_the_project(system):
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    task = system.propose("Rewrite the quickstart", project_id=project["id"])
    # Starting the Task would be refused until the Project is approved, so the Project is the decision.
    found = decisions(system)
    assert [(item["item_type"], item["item_id"]) for item in found] == [("project", project["id"])]
    system.check(item=1, message="The Docs refresh Project waits for approval.")
    assert system.slack.posts[0]["markdown_text"].endswith(f"Reply in this thread: <@{BOT}> **approve it**")
    table = system.db._get_table(table_type="projects")
    with system.db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id == project["id"]).values(status="active"))
    assert [(item["item_type"], item["item_id"]) for item in decisions(system)] == [("task", task["id"])]


def test_a_task_moved_under_an_unapproved_project_while_the_model_chose_is_not_posted(system):
    task = system.propose()
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    system.model.meanwhile = lambda: system.put(task["id"], project_id=project["id"])
    listed = numbers(system)
    result = system.check(item=listed[UPGRADE], message=FOUND)
    assert result["output"]["dropped"] == 1 and system.slack.posts == []


def test_an_error_slack_gives_after_taking_the_message_is_settled_in_the_channel_first(system):
    system.propose()
    system.slack.fails_after_taking = slack_refusal("internal_error")
    first = system.check(item=1, message=FOUND)
    assert first["status"] == "failed"
    assert first["error"] == "Slack did not confirm the post to #agentos (C0AGENTOS): internal_error"
    assert system.receipts()[0]["state"] == "sending" and len(system.slack.posts) == 1
    system.slack.fails_after_taking = None
    # The next check finds the post in the channel and sends nothing.
    assert tally(system.check(item=1, message=FOUND), waiting=1)
    receipt = system.receipts()[0]
    assert (receipt["state"], receipt["ts"]) == ("posted", system.slack.messages[0]["ts"]) and len(
        system.slack.posts
    ) == 1


def test_a_post_with_no_answer_and_no_words_still_names_its_cause(system):
    system.propose()
    system.slack.refuses["chat.postMessage"] = asyncio.TimeoutError()
    first = system.check(item=1, message=FOUND)
    assert first["error"] == "Slack did not confirm the post to #agentos (C0AGENTOS): TimeoutError"
    system.slack.refuses = {"auth.test": asyncio.TimeoutError()}
    system.os._proactive_destination = None
    assert resolve(system).problem == "Slack did not answer the lookup of #agentos: TimeoutError."


def test_a_channel_slack_refuses_later_is_looked_up_again_and_super_agent_says_so(system):
    system.propose()
    resolve(system)
    assert "AgentOS posts them to the Slack channel #agentos (C0AGENTOS)." in instructions(system)
    # The bot is removed from the channel after startup.
    system.slack.refuses["chat.postMessage"] = slack_refusal("not_in_channel")
    system.check(item=1, message=FOUND)
    assert "cannot post: Slack refused the post to #agentos (C0AGENTOS): not_in_channel" in instructions(system)
    system.slack.channels[0]["is_member"] = False
    again = system.check(item=1, message=FOUND)
    assert again["error"] == (
        "Proactive checks cannot post: the bot is not a member of #agentos (C0AGENTOS). Invite it to the channel."
    )
    assert "cannot post: the bot is not a member of #agentos" in instructions(system)
    # Invited again: the refused post goes out once.
    system.slack.refuses.clear()
    system.slack.channels[0]["is_member"] = True
    assert tally(system.check(item=1, message=FOUND), waiting=1, posted=1) and len(system.slack.posts) == 1


def test_nothing_the_model_wrote_notifies_the_channel_or_a_person(system):
    system.propose()
    loud = "<!channel> <!here> @channel @everyone <@U0SOMEONE> <!subteam^S012|team> The upgrade waits."
    # Tokens written inside each other, so that removing one leaves another.
    loud = "<<!x>!channel> <<@U1>@U0SOMEONE> @@here @@@channel <<<!a>!b>!everyone> @Channel @HERE @Everyone " + loud
    system.check(item=1, message=loud)
    posted = system.slack.posts[0]["markdown_text"]
    assert posted.endswith(f"The upgrade waits.\n\n{REPLY_LINE}")
    assert "<!" not in posted and "U0SOMEONE" not in posted
    assert not any(word in posted.lower() for word in ("@channel", "@here", "@everyone"))
    # The reply line still mentions the bot, which is how a reply reaches Super Agent.
    assert posted.count("<@") == 1


def test_the_schedule_is_paused_and_resumed_and_never_changed_or_deleted(system):
    from fastapi.testclient import TestClient

    from agno.scheduler.manager import ScheduleManager

    ensure(system)
    client = TestClient(system.app)
    path = f"/schedules/{PROACTIVE_SCHEDULE_ID}"
    deleted = client.delete(path)
    assert deleted.status_code == 409 and "can only be paused and resumed" in deleted.json()["detail"]
    assert client.patch(path, json={"cron_expr": "0 0 * * *"}).status_code == 409
    with pytest.raises(ValueError, match="built-in schedule of Super Agent's proactive check"):
        ScheduleManager(system.db).delete(PROACTIVE_SCHEDULE_ID)
    assert system.db.get_schedule(PROACTIVE_SCHEDULE_ID)["cron_expr"] == "*/15 * * * *"
    # A pause by a person stays across a restart, even one made while AgentOS had switched the schedule off.
    system.db.update_schedule(PROACTIVE_SCHEDULE_ID, enabled=False, disabled_reason="proactive_off")
    assert client.post(path + "/disable").status_code == 200
    assert ensure(system)["enabled"] is False
    assert client.post(path + "/enable").status_code == 200 and ensure(system)["enabled"] is True


def test_only_an_administrator_pauses_the_schedule_where_permissions_are_checked(tmp_path):
    from fastapi.testclient import TestClient

    system = System(tmp_path, authorization=Authorization(verification_keys=[TOKEN_SECRET], algorithm="HS256"))
    ensure(system)
    client = TestClient(system.app)
    path = f"/schedules/{PROACTIVE_SCHEDULE_ID}/disable"
    member = headers(["schedules:read", "schedules:write", "schedules:delete"], user="sam")
    refused = client.post(path, headers=member)
    assert refused.status_code == 403 and "Only an administrator" in refused.json()["detail"]
    assert client.post(path, headers=headers(["agent_os:admin"], user="ada")).status_code == 200
    assert system.db.get_schedule(PROACTIVE_SCHEDULE_ID)["enabled"] is False
    system.close()


def test_super_agent_pauses_and_resumes_the_check_for_an_administrator_and_cannot_delete_it(tmp_path):
    from agno.os.manager.schedule_control import ScheduleControlTools
    from tests.unit.os.test_company_decision_tools import context

    system = System(tmp_path, authorization=Authorization(verification_keys=[TOKEN_SECRET], algorithm="HS256"))
    ensure(system)
    tools = ScheduleControlTools(system.os)
    admin = context(["agent_os:admin"], user="ada")

    def call(tool, **arguments):
        return asyncio.run(getattr(tools, "a" + tool)(**arguments, _agno_run_context=admin))

    paused = call("pause_schedule", schedule=PROACTIVE_SCHEDULE_ID)
    assert paused.startswith("Paused") and system.db.get_schedule(PROACTIVE_SCHEDULE_ID)["enabled"] is False, paused
    refused = asyncio.run(tools._prepare_delete({"schedule_id": PROACTIVE_SCHEDULE_ID, "name": "x"}, admin))
    if not isinstance(refused, str):
        refused = call("delete_schedule", **refused)
    assert refused.startswith("Not done") and system.db.get_schedule(PROACTIVE_SCHEDULE_ID) is not None, refused
    assert call("resume_schedule", schedule=PROACTIVE_SCHEDULE_ID).startswith("Resumed")
    assert system.db.get_schedule(PROACTIVE_SCHEDULE_ID)["enabled"] is True
    system.close()


def set_project(system, project_id, status):
    table = system.db._get_table(table_type="projects")
    with system.db.Session() as session, session.begin():
        session.execute(table.update().where(table.c.id == project_id).values(status=status))


def test_a_task_of_a_cancelled_project_is_not_raised(system):
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    system.propose("Rewrite the quickstart", project_id=project["id"])
    system.check(item=1, message="The Docs refresh Project waits for approval.")
    # A person says no to the Project. Its Task stays in the backlog and can never start.
    set_project(system, project["id"], "cancelled")
    assert decisions(system) == []
    assert tally(system.check(item=1, message=FOUND)) and len(system.slack.posts) == 1


def test_a_task_whose_project_is_cancelled_while_the_model_chose_is_not_posted(system):
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    set_project(system, project["id"], "active")
    system.propose("Rewrite the quickstart", project_id=project["id"])
    system.model.meanwhile = lambda: set_project(system, project["id"], "cancelled")
    result = system.check(item=1, message=FOUND)
    assert result["output"]["dropped"] == 1 and system.slack.posts == []


def test_an_administrator_by_stored_role_starts_a_check_where_users_are_isolated(tmp_path):
    from fastapi.testclient import TestClient

    authorization = Authorization(verification_keys=[TOKEN_SECRET], algorithm="HS256")
    authorization.define_role("owner", ["agent_os:admin"])
    authorization.assign("ada", "owner")
    system = System(tmp_path, authorization=authorization, user_isolation=True)
    ensure(system)
    client = TestClient(system.app)
    path = f"/schedules/{PROACTIVE_SCHEDULE_ID}/trigger"
    # The schedule has no owner. An administrator whose token carries no scope still finds it.
    # No scheduler runs in this test, so the answer past the lookup and the administrator check is a 503.
    started = client.post(path, headers=headers([], user="ada"))
    assert (started.status_code, started.json()["detail"]) == (503, "Scheduler is not running"), started.text
    refused = client.post(path, headers=headers(["schedules:read", "schedules:write"], user="sam"))
    assert refused.status_code == 403 and "Only an administrator" in refused.json()["detail"]
    system.close()


# ----------------------------------------------------------------- questions are not passed over


def test_two_questions_in_one_check_are_both_raised_one_check_after_the_other(system):
    first = system.in_review("Publish the pricing page", needs_input="Which price list is approved?")
    second = system.in_review("Roll out the new region", needs_input="Who approves the roll-out?")
    listed = numbers(system)
    # The model raises one and does not list the other under later.
    one = system.check(item=listed["Publish the pricing page"], message="The pricing page waits on one answer.")
    assert tally(one, waiting=2, new=2, posted=1, model_runs=1)
    assert [receipt["item_id"] for receipt in system.receipts()] == [first["id"]]
    # The other question was not passed over: the next check shows it again, alone.
    two = system.check(item=1, message="The region roll-out waits on one answer.")
    assert tally(two, waiting=2, new=1, posted=1, model_runs=1)
    assert "Who approves the roll-out?" in system.model.runs[-1]["sent"]
    assert "Which price list is approved?" not in system.model.runs[-1]["sent"]
    assert {receipt["item_id"] for receipt in system.receipts()} == {first["id"], second["id"]}
    assert tally(system.check(item=1, message="x"), waiting=2) and len(system.slack.posts) == 2


def test_a_question_the_model_did_not_raise_is_shown_again_and_a_chore_is_not(system):
    system.in_review("Publish the pricing page", needs_input="Which price list is approved?")
    system.propose("Tidy the README headings")
    for answer in (json.dumps({"item": None, "message": None, "later": []}), "{}"):
        quiet = system.check(answer=answer)
        assert quiet["output"]["posted"] == 0 and quiet["output"]["model_runs"] == 1
    # The chore was passed over once. The question is the only item the model is still shown.
    assert [receipt["title"] for receipt in system.receipts()] == ["Tidy the README headings"]
    raised = system.check(item=1, message="The pricing page waits on one answer.")
    assert tally(raised, waiting=2, new=1, posted=1, model_runs=1)
    assert tally(system.check(item=1, message="x"), waiting=2)


def test_no_retry_and_no_answer_is_asked_for_under_a_cancelled_project(system):
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    set_project(system, project["id"], "active")
    failed = system.propose("Sync the docs", project_id=project["id"])
    system.put(
        failed["id"],
        status="in_review",
        result={"status": "ERROR", "content": "The sync timed out."},
        transitions=[{"target": "in_progress", "attempt": 1, "created_at": 1}],
    )
    asked = system.propose("Rewrite the quickstart", project_id=project["id"])
    system.finish(asked["id"], 1, needs_input="Which quickstart is current?")
    done = system.propose("Write release note 1", project_id=project["id"])
    system.finish(done["id"], 1, content="Done.")
    assert {item["kind"] for item in decisions(system)} == {"failed", "needs_input", "in_review"}
    system.check(item=numbers(system)["Sync the docs"], message="The docs sync failed.")
    # The Project is cancelled: no Task of it can change, so no retry, answer or completion is asked for.
    set_project(system, project["id"], "cancelled")
    assert decisions(system) == []
    assert tally(system.check(item=1, message="x")) and len(system.slack.posts) == 1
    # A reply under the post made before is told why its action no longer applies.
    told = system.thread(system.slack.messages[0]["ts"])
    assert told["state now"] == (
        "changed since the original post: its Project stops it: Cannot start Task work in a cancelled Project"
    )


def test_the_post_is_sent_once_by_the_client_whatever_happens_to_the_connection(system):
    system.propose()
    system.check(item=1, message=FOUND)
    # A post Slack took and whose answer was lost is settled by the next check, not sent again by the client.
    assert system.slack.resends is False and len(system.slack.posts) == 1


# ----------------------------------------------------------------- stored names


def test_receipts_and_posts_keep_their_stored_names_across_a_restart(system, tmp_path):
    """The file, its key and the Slack metadata keep the names they were first written with."""
    system.propose()
    asked = system.in_review("Publish the pricing page")
    system.finish(asked["id"], 2, needs_input="Which price list is approved?")
    system.check(item=numbers(system)["Publish the pricing page"], message="The pricing page waits on one answer.")
    stored = asyncio.run(proactive._ProactiveReceipts(system.db).files.aread_with_meta("offers.json"))
    receipts = json.loads(stored.content)["offers"]
    assert {receipt["title"]: receipt["state"] for receipt in receipts} == {
        UPGRADE: "passed",
        "Publish the pricing page": "posted",
    }
    posted = next(receipt for receipt in receipts if receipt["state"] == "posted")
    assert system.slack.posts[0]["metadata"] == {
        "event_type": "agno_proactive_offer",
        "event_payload": {"offer_id": posted["id"]},
    }

    restarted = system.restart(tmp_path)
    # The upgrade nobody raised stays quiet, and the question is not asked twice.
    assert tally(restarted.check(item=1, message="x"), waiting=2) and len(restarted.slack.posts) == 1
    # A reply to the original post still reaches its Task and the attempt that asked.
    told = restarted.thread(posted["ts"])
    assert told["item"] == f'Task "Publish the pricing page" (ID {asked["id"]}) under Goal "AgentOS maintenance"'
    assert told["act on version"] == {"attempt": 2} and told["state now"] == "still waiting, as in the original post"
    assert told["requested action"].startswith("Answer and retry")
    restarted.close()


def test_a_reply_about_a_failure_is_given_the_failed_attempt_and_told_what_a_retry_came_to(system):
    failed = system.propose("Sync the docs")
    system.finish(failed["id"], 1, status="ERROR", content="The sync timed out.")
    system.check(item=1, message="The docs sync failed.")
    ts = system.slack.messages[0]["ts"]
    told = system.thread(ts)
    # The retry tool is bound to the failure the person saw, by the Task and the attempt.
    assert (told["item id"], told["failed attempt"]) == (failed["id"], 1)
    assert told["state now"] == "still waiting, as in the original post"
    retried = "changed since the original post: the Task was retried after the failure in the original post. "
    # Someone retried it and attempt 2 failed too. A late reply still carries attempt 1.
    system.finish(failed["id"], 2, status="ERROR", content="The sync timed out again.")
    told = system.thread(ts)
    assert told["state now"] == retried + "It is on attempt 2, whose run failed as well"
    assert told["failed attempt"] == 1 and "The requested action no longer applies" in told["to act"]
    system.finish(failed["id"], 2, content="Synced.")
    assert system.thread(ts)["state now"] == retried + "It is on attempt 2, whose run finished and waits for review"
    system.put(failed["id"], status="in_progress")
    assert system.thread(ts)["state now"] == retried + "It is on attempt 2, which is running"


# ----------------------------------------------------------------- only actions a person can take


def test_a_review_whose_project_is_cancelled_while_the_model_chose_is_not_posted(system):
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    set_project(system, project["id"], "active")
    done = system.propose("Write release note 1", project_id=project["id"])
    system.finish(done["id"], 1, content="Done.")
    system.model.meanwhile = lambda: set_project(system, project["id"], "cancelled")
    result = system.check(item=1, message="The release note waits for review.")
    # Completing a Task of a cancelled Project is refused, so "complete it" is not posted.
    assert result["output"]["dropped"] == 1 and system.slack.posts == []


# ----------------------------------------------------------------- one post while delivery is unsure


def two_checks(system, monkeypatch, stands_still_at):
    """Worker A stands still at one point of its send, its lease runs out, worker B runs a whole check, A goes on.

    Returns both run records. stands_still_at is "receipt written" or "last look at the lease".
    """
    from agno.fs import FileSystem

    ahead = {"seconds": 0.0}
    monkeypatch.setattr(proactive, "time", SimpleNamespace(time=lambda: time.time() + ahead["seconds"]))
    save, read = proactive._ProactiveReceipts.asave, FileSystem.aread_with_meta
    schedule = SimpleNamespace(timeout_seconds=30)

    async def run():
        reached, go_on, written = asyncio.Event(), asyncio.Event(), {"receipt": False}

        async def stand_still():
            if not reached.is_set():
                reached.set()
                await go_on.wait()

        async def saves(self, receipts, version):
            saved = await save(self, receipts, version)
            if any(receipt.get("state") == "sending" for receipt in receipts):
                written["receipt"] = True
                if stands_still_at == "receipt written":
                    await stand_still()
            return saved

        async def reads(self, path, *args, **kwargs):
            found = await read(self, path, *args, **kwargs)
            if path == proactive._LOCK_PATH and written["receipt"] and stands_still_at == "last look at the lease":
                # The lease read as A's own. A stands still with that answer in hand.
                await stand_still()
            return found

        monkeypatch.setattr(proactive._ProactiveReceipts, "asave", saves)
        monkeypatch.setattr(FileSystem, "aread_with_meta", reads)
        system.model.plans.append(json.dumps({"item": 1, "message": FOUND, "later": []}))
        worker_a = asyncio.create_task(proactive._run_proactive_check(system.os, schedule))
        await reached.wait()
        ahead["seconds"] = proactive._LEASE_SECONDS + 1
        second = await proactive._run_proactive_check(system.os, schedule)
        go_on.set()
        return await worker_a, second

    return asyncio.run(run())


@pytest.mark.parametrize("stands_still_at", ["receipt written", "last look at the lease"])
def test_a_check_that_stood_still_past_its_lease_does_not_post_and_neither_does_the_one_that_took_over(
    system, monkeypatch, stands_still_at
):
    system.propose()
    first, second = two_checks(system, monkeypatch, stands_still_at)
    # B found A's receipt and no post in the channel. That does not show A sent nothing, so B sends nothing.
    assert second["status"] == "success" and tally(second, waiting=1)
    # A comes back with its receipt, and with its last answer about the lease, and does not call Slack.
    assert first["status"] == "failed" and first["error"].startswith("This check ran past its lease and stopped")
    assert system.slack.calls.count("chat.postMessage") == 0 and system.slack.posts == []
    assert [receipt["state"] for receipt in system.receipts()] == ["sending"]
    # The checks after them do not send it either.
    monkeypatch.setattr(proactive._ProactiveReceipts, "asave", proactive._ProactiveReceipts.asave)
    assert tally(system.check(item=1, message="x"), waiting=1) and system.slack.posts == []


def test_a_post_slack_showed_minutes_after_the_send_is_found_and_not_sent_again(system, monkeypatch):
    system.propose()
    stop_after_the_post(system, monkeypatch)
    # Slack took the post and showed it five minutes later. The search has no end time, so it is in it.
    system.slack.messages[0]["landed"] += 300
    assert tally(system.check(item=1, message=FOUND), waiting=1)
    receipt = system.receipts()[0]
    assert (receipt["state"], receipt["ts"]) == ("posted", system.slack.messages[0]["ts"]) and len(
        system.slack.posts
    ) == 1


def test_a_post_slack_shows_between_two_pages_of_the_search_is_not_sent_again(system):
    system.propose()
    system.slack.fails_after_taking = TimeoutError("no answer")
    system.check(item=1, message=FOUND)
    system.slack.fails_after_taking = None
    sends = system.slack.calls.count("chat.postMessage")
    # Slack took the post and does not show it yet. It shows it after the search read page one, above
    # the page the search reads next.
    late = system.slack.messages.pop()
    system.slack.pages_before = 1
    system.slack.before_page[1] = lambda: system.slack.messages.append({**late, "landed": time.time()})
    assert tally(system.check(item=1, message="x"), waiting=1)
    # The search read the channel to its end without the post, and nothing is sent.
    assert system.receipts()[0]["state"] == "sending" and system.slack.calls.count("chat.postMessage") == sends
    # The next search starts at the newest page and finds it.
    assert tally(system.check(item=1, message="x"), waiting=1)
    receipt = system.receipts()[0]
    assert (receipt["state"], receipt["ts"]) == ("posted", late["ts"]) and "error" not in receipt
    assert system.slack.calls.count("chat.postMessage") == sends and len(system.model.runs) == 1
    assert (
        len([post for post in system.slack.posts if post["metadata"]["event_payload"]["offer_id"] == receipt["id"]])
        == 1
    )


def test_a_reply_under_a_post_whose_delivery_is_unsure_is_given_that_post_and_other_threads_are_ordinary(
    system, monkeypatch
):
    # The fake Slack thread timestamps start at this instant. Keep the receipt on the same clock.
    monkeypatch.setattr(time, "time", lambda: 1796492745.0)
    task = system.propose()
    stop_after_the_post(system, monkeypatch)
    # The receipt was written before Slack showed the post, as it always is.
    system.age(0.5)
    ts = system.slack.messages[0]["ts"]
    told = system.thread(ts)
    # Slack shows the post at the top of this thread, so the reply is answered before a check confirms it.
    assert (told["item id"], told["state now"]) == (task["id"], "still waiting, as in the original post")
    assert told["original post"] == f"{FOUND}\n\n{REPLY_LINE}" and system.receipts()[0]["state"] == "sending"
    # Every other thread in the channel is an ordinary thread while the delivery stays unsure: one a
    # person started, one in another channel, and this one when Slack cannot be read.
    assert system.thread(f"{int(time.time())}.000000") is None
    assert system.thread(ts, channel="C0OTHER") is None
    system.slack.refuses["conversations.replies"] = slack_refusal("missing_scope")
    assert system.thread(ts) is None
    system.slack.refuses.clear()
    # Once a check confirmed the post, the receipt answers and Slack is not asked.
    assert tally(system.check(item=1, message=FOUND), waiting=1)
    asked = system.slack.calls.count("conversations.replies")
    assert system.thread(ts)["state now"] == "still waiting, as in the original post"
    assert system.slack.calls.count("conversations.replies") == asked


def test_a_question_an_earlier_version_passed_over_is_asked_and_one_already_posted_stays_quiet(system):
    quiet = system.in_review("Publish the pricing page", needs_input="Which price list is approved?")
    system.in_review("Roll out the new region", needs_input="Who approves the roll-out?")
    system.check(item=numbers(system)["Roll out the new region"], message="The roll-out waits on one answer.")

    async def passed_over_by_an_earlier_version():
        store = proactive._ProactiveReceipts(system.db)
        receipts, version = await store.aload()
        key = f"task:{quiet['id']}:needs_input:0"
        legacy = {"key": key, "state": "passed", "kind": "needs_input", "item_type": "task", "item_id": quiet["id"]}
        await store.asave([*receipts, {**legacy, "title": "Publish the pricing page", "at": int(time.time())}], version)

    asyncio.run(passed_over_by_an_earlier_version())
    asked = system.check(item=1, message="The pricing page waits on one answer.")
    assert tally(asked, waiting=2, new=1, posted=1, model_runs=1)
    assert sorted(receipt["state"] for receipt in system.receipts()) == ["posted", "posted"]
    assert tally(system.check(item=1, message="x"), waiting=2) and len(system.slack.posts) == 2


# ----------------------------------------------------------------- the check's data boundary


def test_the_check_sends_the_provider_no_store_or_tool_and_super_agents_model_keeps_them(tmp_path, monkeypatch):
    from agno.models.openai import OpenAIResponses

    files = {"type": "file_search", "vector_store_ids": ["vs_company_files"]}
    model = OpenAIResponses(id="gpt-5.6-luna", api_key="test", request_params={"tools": [files], "user": "acme"})
    system = System(tmp_path, model=model)
    system.propose()
    sent: list = []

    async def create(**request):
        sent.append(request)
        raise RuntimeError("the request is all this test reads")

    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    monkeypatch.setattr(OpenAIResponses, "get_async_client", lambda self: client)
    result = asyncio.run(proactive._run_proactive_check(system.os, SimpleNamespace(timeout_seconds=30)))
    assert result["status"] == "failed" and len(sent) == 1
    # The request that left for the provider names no tool and no file store, and keeps the other settings.
    assert "tools" not in sent[0] and "vs_company_files" not in json.dumps(sent[0], default=str)
    assert sent[0]["user"] == "acme" and sent[0]["model"] == "gpt-5.6-luna"
    # The model Super Agent talks with is the same object with the same settings.
    assert system.os.manager.model is model and model.request_params == {"tools": [files], "user": "acme"}
    assert model.get_request_params()["tools"] == [files]
    system.close()


def provider_requests(monkeypatch):
    """The requests that reach the OpenAI client, which answers none of them."""
    from agno.models.openai import OpenAIResponses

    sent: list = []

    async def create(**request):
        sent.append(request)
        raise RuntimeError("the request is all this test reads")

    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    monkeypatch.setattr(OpenAIResponses, "get_async_client", lambda self: client)
    return sent


def test_the_check_continues_no_earlier_response_of_the_provider(tmp_path, monkeypatch):
    from agno.models.message import Message
    from agno.models.openai import OpenAIResponses

    earlier = {"previous_response_id": "resp_earlier", "conversation": "conv_acme", "user": "acme"}
    model = OpenAIResponses(id="o4-mini", api_key="test", request_params=dict(earlier))
    system = System(tmp_path, model=model)
    system.propose()
    sent = provider_requests(monkeypatch)
    asyncio.run(proactive._run_proactive_check(system.os, SimpleNamespace(timeout_seconds=30)))
    assert len(sent) == 1 and sent[0]["user"] == "acme"
    assert "previous_response_id" not in sent[0] and "conversation" not in sent[0]
    # Nor is a response of an earlier run continued, as Super Agent's model does for its own turns.
    turns = [Message(role="assistant", content="x", provider_data={"response_id": "resp_1"}), Message(role="user")]
    bare = proactive._bare(model)
    assert "previous_response_id" not in bare.get_request_params(messages=turns)
    assert model.get_request_params(messages=turns)["previous_response_id"] == "resp_earlier"
    assert model.request_params == earlier and model.use_previous_response_id is True
    system.close()


def test_a_model_that_adds_a_tool_to_every_request_is_not_asked_and_the_check_says_why(tmp_path, monkeypatch):
    from agno.models.openai import OpenAIResponses

    model = OpenAIResponses(id="o4-mini-deep-research", api_key="test")
    system = System(tmp_path, model=model)
    system.propose()
    sent = provider_requests(monkeypatch)
    for _ in range(2):
        result = asyncio.run(proactive._run_proactive_check(system.os, SimpleNamespace(timeout_seconds=30)))
        assert result["status"] == "failed" and result["error"] == (
            "the check did not ask its model: a check is answered with no tools, and o4-mini-deep-research sends "
            "tools with every request. Proactive checks need a Super Agent model that answers without."
        )
        assert tally(result, waiting=1, new=1)
    # Nothing left for the provider, nothing was posted, and no receipt was written.
    assert sent == [] and system.slack.posts == [] and system.receipts() == []
    system.close()


@pytest.mark.parametrize("as_object", [False, True])
def test_a_gemini_file_store_in_the_generation_config_is_not_in_the_checks_request(as_object):
    pytest.importorskip("google.genai")
    from google.genai.types import FileSearch, GenerateContentConfig, Tool

    from agno.models.google import Gemini

    store = Tool(file_search=FileSearch(file_search_store_names=["fileSearchStores/acme-contracts"]))
    config = (
        GenerateContentConfig(tools=[store], temperature=0.2) if as_object else {"tools": [store], "temperature": 0.2}
    )
    model = Gemini(
        id="gemini-3-pro",
        api_key="test",
        generation_config=config,
        generative_model_kwargs={"cached_content": "cachedContents/acme"},
        file_search_store_names=["fileSearchStores/acme-handbook"],
        search=True,
    )
    assert "acme-contracts" in repr(model.get_request_params()) or "acme-handbook" in repr(model.get_request_params())
    request = proactive._bare(model).get_request_params()
    # The request the check builds names no store, no search and no cached content, and keeps the temperature.
    assert proactive._hosted_left(request) == [] and "acme" not in repr(request)
    assert request["config"].temperature == 0.2
    # Super Agent's model is as it was set up.
    assert model.generation_config is config and model.search is True
    assert model.file_search_store_names == ["fileSearchStores/acme-handbook"]
    assert proactive._hosted_left(model.get_request_params()) != []


@pytest.mark.parametrize(
    "settings, left",
    [
        ({"search": True, "url_context": True, "file_search_store_names": ["stores/acme"]}, {"search": False}),
        ({"mcp_servers": [object()], "skills": [{"type": "anthropic", "skill_id": "pdf"}]}, {"mcp_servers": None}),
        ({"extra_body": {"tools": [{"type": "web_search"}], "user": "acme"}}, {"extra_body": {"user": "acme"}}),
    ],
)
def test_a_models_own_searches_servers_and_stores_are_left_out_of_the_check(settings, left):
    model = SimpleNamespace(id="any", request_params=None, **settings)
    bare = proactive._bare(model)
    assert bare is not model and all(getattr(bare, name) == value for name, value in left.items())
    assert not any(getattr(bare, name, None) for name in proactive._HOSTED_FIELDS)
    assert all(getattr(model, name) == value for name, value in settings.items())


def pilot_finding(system, reporter="routine"):
    from tests.unit.os.routers.test_company_findings import PILOT

    links = PILOT["evidence_links"]
    for name in ("sales", "engineering"):
        system.db.create_source(dict(id=name, goal_id=GOAL, reference="#" + name, type="slack", created_at=1))
    origin = (
        {"routine_id": "watch", "schedule_run_id": "tick"} if reporter == "routine" else {f"{reporter}_id": "watch"}
    )
    row, _ = system.db.create_finding(
        dict(
            id="pilot",
            goal_id=GOAL,
            **origin,
            run_id="run",
            created_at=1,
            evidence=[
                dict(source_id=name, link=link, content_hash="abc")
                for name, link in zip(("sales", "engineering"), links)
            ],
            **{k: v for k, v in PILOT.items() if k != "evidence_links"},
        )
    )
    return row


@pytest.mark.parametrize("reporter", ["routine", "agent", "team"])
def test_finding_post_preserves_evidence_without_asking_for_approval(system, tmp_path, reporter):
    from fastapi.testclient import TestClient

    row = pilot_finding(system, reporter)
    client = TestClient(system.app)
    counts = "/company/attention/counts?kind=finding"
    assert client.get(counts).json()["total_count"] == 1
    result = system.check(item=1, message="Start work now?")
    assert tally(result, waiting=1, new=1, posted=1, model_runs=1)
    (post,) = system.slack.posts
    assert post["channel"] == CHANNEL_ID and not post["unfurl_links"]
    assert "Start work" not in post["text"] and "start it" not in post["text"]
    for field in ("title", "finding", "why_it_matters", "recommendation", "uncertainty"):
        assert row[field] in post["text"]
    assert all(item["link"] in post["text"] for item in row["evidence"])
    ts = system.slack.messages[0]["ts"]
    assert client.get(counts).json()["total_count"] == 0
    saved = client.get("/company/findings/pilot").json()
    assert saved["delivery"]["message_ts"] == ts and saved["delivery"]["channel_id"] == CHANNEL_ID
    assert saved["acknowledged_at"] is None
    assert saved[f"{reporter}_id"] == "watch"
    reply = system.thread(ts)
    assert reply["item"] == "Finding" and reply["goal id"] == GOAL and reply["item id"] == "pilot"
    assert "acknowledge_goal_findings" in reply["to act"] and "finding_id" in reply["to act"]
    assert "requested action" not in reply and reply["original post"] == post["text"]
    assert system.thread(ts, "another-channel") is None
    assert not system.db.get_tasks()[0]
    system.age(91)
    restarted = system.restart(tmp_path)
    try:
        assert tally(restarted.check(), waiting=0, model_runs=0, posted=0)
        assert not restarted.receipts()
        assert restarted.db.get_finding("pilot") == saved
    finally:
        restarted.close()


def test_company_wide_finding_without_a_goal_stays_in_attention(system):
    system.db.create_finding(dict(id="company", finding="Customers need CSV exports.", created_at=1))
    assert tally(system.check())
    assert not system.slack.posts
    assert system.db.get_findings(company_only=True, pending_only=True)[1] == 1


def test_finding_title_stays_out_of_schedule_history(tmp_path):
    from fastapi.testclient import TestClient

    from agno.company.routines import _CompanyScheduleExecutor

    auth = Authorization(verification_keys=[TOKEN_SECRET], algorithm="HS256")
    system = System(tmp_path, authorization=auth)
    try:
        asyncio.run(auth._aprovision_service_accounts(system.os._service_account_db))
        row = pilot_finding(system)
        executor = _CompanyScheduleExecutor(
            system.os, system.app, base_url="http://agentos", internal_service_token="t"
        )
        system.model.plans.append(json.dumps({"item": 1, "message": row["title"]}))
        run = asyncio.run(executor.execute(ensure(system), system.db, release_schedule=False))
        assert run["output"]["posted"] == 1 and row["title"] in system.slack.posts[0]["text"]
        client = TestClient(system.app)
        reader = headers(["schedules:read"], user="sam")
        assert client.get("/company/findings/pilot", headers=reader).status_code == 403
        history = f"/schedules/{PROACTIVE_SCHEDULE_ID}/runs"
        for path in (history, f"{history}/{run['id']}"):
            response = client.get(path, headers=reader)
            assert response.status_code == 200 and run["id"] in response.text
            assert row["title"] not in response.text
    finally:
        system.close()


@pytest.mark.parametrize("change", ["acknowledge", "acknowledge_all", "archive"])
def test_finding_settled_while_choosing_stays_quiet(system, change):
    pilot_finding(system)
    system.model.meanwhile = {
        "acknowledge": lambda: system.db.acknowledge_finding("pilot", "Sam"),
        "acknowledge_all": lambda: system.db.acknowledge_goal_findings(GOAL, "Sam"),
        "archive": lambda: system.db.delete_goal(GOAL),
    }[change]
    assert system.check(item=1, message="pilot")["output"]["dropped"] == 1
    assert not system.slack.posts


def test_refusal_leaves_a_finding_pending_and_retries_once(system):
    pilot_finding(system)
    system.slack.refuses["chat.postMessage"] = slack_refusal("not_in_channel")
    assert system.check(item=1, message="pilot")["status"] == "failed"
    assert system.db.get_findings(pending_only=True)[1] == 1
    system.slack.refuses.clear()
    assert system.check()["output"]["posted"] == 1
    assert system.db.get_findings(pending_only=True)[1] == 0
    assert len(system.slack.posts) == 1


@pytest.mark.parametrize("days", [0, 1, 3])
def test_lost_finding_confirmation_is_recovered_without_sending_again(system, days):
    pilot_finding(system)
    system.slack.fails_after_taking = TimeoutError()
    assert system.check(item=1, message="pilot")["status"] == "failed"
    assert system.db.get_findings(pending_only=True)[1] == 1
    system.slack.fails_after_taking = None
    system.age(days)
    assert system.check()["output"]["posted"] == 0
    assert system.db.get_findings(pending_only=True)[1] == 0
    assert len(system.slack.posts) == 1


def test_late_search_for_an_unconfirmed_finding_stops_without_resending(system):
    pilot_finding(system)
    system.slack.refuses["chat.postMessage"] = TimeoutError()
    assert system.check(item=1, message="pilot")["status"] == "failed"
    system.slack.refuses.clear()
    system.age(2)
    for _ in range(2):
        assert system.check()["output"]["posted"] == 0
    assert system.slack.calls.count("conversations.history") == 1
    assert system.slack.calls.count("chat.postMessage") == 1
    assert system.db.get_findings(pending_only=True)[1] == 1


@pytest.mark.parametrize("interruption", ["ratelimited", "timeout", "page_budget", "after_miss"])
def test_interrupted_late_finding_search_resumes(system, interruption):
    pilot_finding(system)
    system.slack.fails_after_taking = TimeoutError()
    assert system.check(item=1, message="pilot")["status"] == "failed"
    system.slack.fails_after_taking = None
    if interruption == "after_miss":
        # Slack did not show the post on the first pass. The next pass fails just before the cutoff.
        late = system.slack.messages.pop()
        assert tally(system.check(), waiting=1)
        system.slack.messages.append(late)
    else:
        system.age(2)
    if interruption == "page_budget":
        system.slack.pages_before = proactive._HISTORY_PAGES
    else:
        system.slack.refuses["conversations.history"] = (
            slack_refusal("ratelimited") if interruption == "ratelimited" else TimeoutError()
        )
    assert system.check()["output"]["posted"] == 0
    assert system.db.get_findings(pending_only=True)[1] == 1
    system.slack.refuses.clear()
    system.age(3)
    assert tally(system.check())
    if interruption == "page_budget":
        assert system.slack.cursors[-1] == str(proactive._HISTORY_PAGES)
    assert system.db.get_finding("pilot")["delivery"]["message_ts"] == system.slack.messages[0]["ts"]
    assert len(system.slack.posts) == 1


def test_verified_finding_reply_clears_attention_after_history_search_stops(system):
    pilot_finding(system)
    system.slack.fails_after_taking = TimeoutError()
    assert system.check(item=1, message="pilot")["status"] == "failed"
    system.slack.fails_after_taking = None
    system.age(2)
    late = system.slack.messages.pop()
    assert tally(system.check(), waiting=1)
    system.slack.messages.append(late)
    ts = late["ts"]
    assert system.thread(ts, "another-channel") is None
    assert system.thread(f"{int(time.time())}.000000") is None
    assert system.db.get_findings(pending_only=True)[1] == 1
    assert system.thread(ts)["item id"] == "pilot"
    saved = system.db.get_finding("pilot")
    assert saved["delivery"]["message_ts"] == ts and saved["delivery"]["channel_id"] == CHANNEL_ID
    assert saved["acknowledged_at"] is None and system.db.get_findings(pending_only=True)[1] == 0
    assert tally(system.check())
    assert system.receipts()[0]["state"] == "posted"
    assert system.slack.calls.count("conversations.history") == 1 and len(system.slack.posts) == 1
    assert system.thread(ts)["item id"] == "pilot" and system.db.get_finding("pilot") == saved


@pytest.mark.asyncio
async def test_scheduler_needs_live_findings_access_for_discovery_and_retry(tmp_path, monkeypatch):
    from agno.company.routines import _CompanyScheduleExecutor
    from agno.os.authz import Role

    auth = Authorization(
        roles=[Role("owner", scopes=["agent_os:admin"])], verification_keys=[TOKEN_SECRET], algorithm="HS256"
    )
    system = System(tmp_path, authorization=auth)
    try:
        await auth._aprovision_service_accounts(system.os._service_account_db)
        defaults = await auth.aget_role_scopes("scheduler")
        decisions_only = [scope for scope in defaults if not scope.startswith("findings:")]
        executor = _CompanyScheduleExecutor(
            system.os, system.app, base_url="http://agentos", internal_service_token="t"
        )
        schedule = Schedule.from_dict(await proactive._ensure_proactive_schedule(system.os))
        row = pilot_finding(system)

        async def check(message=None):
            if message:
                system.model.plans.append(json.dumps({"item": 1, "message": message}))
            return await executor._call_endpoint(schedule)

        with monkeypatch.context() as patch:
            patch.setattr(system.db, "get_findings", Mock(side_effect=AssertionError("read without permission")))
            await auth.aset_role_scopes("scheduler", decisions_only)
            assert tally(await check(), waiting=0, model_runs=0)

        await auth.aset_role_scopes("scheduler", defaults)
        system.slack.refuses["chat.postMessage"] = slack_refusal("not_in_channel")
        assert (await check("pilot"))["status"] == "failed"
        system.slack.refuses.clear()

        # Losing access also suspends delivery of a previously refused post.
        await auth.aset_role_scopes("scheduler", decisions_only)
        system.propose()
        with monkeypatch.context() as patch:
            patch.setattr(system.db, "get_finding", Mock(side_effect=AssertionError("retry without permission")))
            assert tally(await check(FOUND), waiting=1, new=1, posted=1, model_runs=1)
        assert row["title"] not in system.model.runs[-1]["sent"]
        assert REPLY_LINE in system.slack.posts[0]["markdown_text"]
        assert system.db.get_finding(row["id"])["delivery"] is None

        # Sharing and recording Slack delivery only require read access.
        await auth.aset_role_scopes("scheduler", [*decisions_only, "findings:read"])
        assert tally(await check(), waiting=2, posted=1, model_runs=0)
        assert row["title"] in system.slack.posts[1]["text"]
        assert system.db.get_finding(row["id"])["delivery"] is not None
    finally:
        system.close()


def test_a_finding_shares_the_limit_with_decisions_and_can_be_left_in_attention(system):
    pilot_finding(system)
    system.propose()
    assert system.check(item=2, message=FOUND)["output"]["posted"] == 1
    assert REPLY_LINE in system.slack.posts[0]["markdown_text"]
    assert system.db.get_findings(pending_only=True)[1] == 1
    assert system.check()["output"]["model_runs"] == 0


def test_finding_cannot_mention_people_or_post_local_paths(system):
    row = pilot_finding(system)
    row.update(finding="<!channel> @here <@U123> <https://bad|hey> & more")
    row["evidence"] += [
        {"link": value} for value in ("file:///Users/person/foo", "https://bad|<!here>", "https://a:b@work")
    ]
    text = proactive._finding_text(proactive._finding(row, {"name": "Pilot"}))
    assert all(word not in text for word in ("<!", "@here", "<@", "<https://bad", "/Users", "a:b"))
    assert "Full evidence on the Goal" in text


def test_interrupted_delivery_write_finishes_before_a_second_post(system, monkeypatch):
    pilot_finding(system)
    with monkeypatch.context() as patch:
        patch.setattr(system.db, "record_finding_delivery", Mock(side_effect=RuntimeError("unavailable")))
        with pytest.raises(RuntimeError, match="unavailable"):
            system.check(item=1, message="pilot")
    assert system.receipts()[0]["state"] == "posted"
    assert system.db.get_findings(pending_only=True)[1] == 1
    assert system.check()["output"]["posted"] == 0
    assert system.db.get_findings(pending_only=True)[1] == 0
    assert len(system.slack.posts) == 1


def test_an_unconfirmed_finding_stays_in_attention_without_a_blind_retry(system, monkeypatch):
    from unittest.mock import AsyncMock

    pilot_finding(system)
    send = AsyncMock(return_value={"ok": True, "channel": CHANNEL_ID})
    monkeypatch.setattr(system.slack, "chat_postMessage", send)
    assert system.check(item=1, message="pilot")["status"] == "failed"
    assert system.check()["output"]["posted"] == 0
    assert send.await_count == 1
    assert system.db.get_findings(pending_only=True)[1] == 1
