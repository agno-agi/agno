"""With OSManager(proactive=True), Super Agent offers the company's waiting work in Slack: each decision once."""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agno.company.manager import CompanyManager
from agno.db.schemas.scheduler import (
    PROACTIVE_CHECK_METADATA_KEY,
    PROACTIVE_SCHEDULE_ID,
    RESERVED_RUN_METADATA_KEYS,
    Schedule,
)
from agno.db.sqlite import SqliteDb
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, CompanyConfig, OSManager, Proactive
from agno.os.authz import Authorization
from agno.os.manager import finished_work, linked_work, proactive
from agno.os.manager.finished_work import READ_TOOLS
from agno.registry import Registry
from agno.run import RunContext
from agno.run.authorization import PROACTIVE_CHECK_REFUSAL, current_authorization
from agno.run.background import await_background_runs
from tests.unit.os.test_mini_agent_tasks import ScriptedModel

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

SECRET = "proactive-tests-secret-at-least-32-bytes"
# The names the AgentOS template ships with.
CHANNEL = "#agentos"
CHANNEL_ID = "C0AGENTOS"
BOT = "U0SUPERAGENT"
GOAL = "this-agentos"
UPGRADE = "Upgrade to Agno 3.3.2"
FOUND = f"**{UPGRADE}** is proposed by the maintenance Routine and nobody has accepted it."
REPLY_LINE = f"Reply in this thread: <@{BOT}> **start it**"


def slack_refusal(code):
    """An answer from Slack that refuses the call."""
    error = RuntimeError(code)
    error.response = Mock(data={"ok": False, "error": code})  # type: ignore[attr-defined]
    return error


class Checker(ScriptedModel):
    """Super Agent's model. Each run calls its planned tools, then gives its planned answer."""

    def __init__(self):
        super().__init__()
        self.plans: list = []
        self.runs: list = []
        self.reply = "done"

    def invoke(self, messages, tools=None, **kwargs):
        fresh = [m for m in messages if not m.from_history and m.role != "system"]
        results = [str(m.content) for m in fresh if m.role == "tool"]
        if not results:
            self.script, self.reply = self.plans.pop(0) if self.plans else ([], "done")
            self.runs.append(
                {
                    "sent": "\n".join(str(m.content) for m in fresh if m.role == "user"),
                    "offered": {tool["function"]["name"] for tool in tools or []},
                    "authority": current_authorization(),
                    "history": [str(m.content) for m in messages if m.from_history],
                }
            )
        self.runs[-1]["results"] = results
        if len(results) < len(self.script):
            name, arguments = self.script[len(results)]
            call = {
                "id": f"call-{len(results)}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            return ModelResponse(role="assistant", tool_calls=[call], response_usage=MessageMetrics())
        return ModelResponse(role="assistant", content=self.reply, response_usage=MessageMetrics())


class FakeSlack:
    """A Slack interface as a check uses it, with a workspace that records what it is asked."""

    type = "slack"

    def __init__(self, team, prefix="/slack"):
        self.team, self.prefix = team, prefix
        self.channels = [{"id": CHANNEL_ID, "name": "agentos", "is_member": True}]
        self.messages: list = []
        self.calls: list = []
        self.refuses: dict = {}
        self.ctx = SimpleNamespace(markdown=True, unfurl_links=True, unfurl_media=False, web=lambda: self)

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
        return {"ok": True, "user_id": BOT}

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
        return {"ok": True, "messages": [{"ts": m["ts"], "metadata": m["sent"]["metadata"]} for m in self.messages]}

    async def chat_postMessage(self, **message):
        self._call("chat.postMessage")
        ts = f"1796492745.{len(self.messages) + 1:06d}"
        self.messages.append({"ts": ts, "sent": message})
        return {"ok": True, "channel": CHANNEL_ID, "ts": ts}


class System:
    """An AgentOS with Company, Super Agent, Slack and the template's Goal, on a database a restart keeps."""

    def __init__(self, tmp_path, setting=True, slack=True, scheduler=True, company=True, workspace=None, **settings):
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.db = SqliteDb(db_file=str(tmp_path / "os.db"))
        self.model = Checker()
        self.os = AgentOS(
            id="proactive",
            db=self.db,
            registry=Registry(),
            manager=OSManager(model=self.model, access_docs=False, proactive=setting),
            scheduler=scheduler,
            telemetry=False,
            **({"company": CompanyConfig()} if company else {}),
            **settings,
        )
        self.app = self.os.get_app()
        # The lifespans publish the app to Super Agent's tools; these tests have no lifespan.
        self.os._manager_app = self.os._company_app = self.app
        self.slack = workspace or FakeSlack(self.os.manager)
        self.slack.team = self.os.manager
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

    def finish(self, task_id, attempt, **result):
        now = int(time.time())
        history = [
            {"target": "in_progress", "attempt": attempt, "created_at": now},
            {"target": "in_review", "created_at": now},
        ]
        self.put(task_id, status="in_review", transitions=history, result={"status": "COMPLETED", **result})

    def check(self, *calls, item=None, message=None, later=(), answer=None):
        """One proactive check, as the schedule runs it: Super Agent calls the planned tools, then answers."""
        if answer is None:
            answer = json.dumps({"item": item, "message": message, "later": list(later)})
        self.model.plans.append((list(calls), answer))

        async def run():
            try:
                return await proactive._run_proactive_check(self.os, self.app, SimpleNamespace(timeout_seconds=30))
            finally:
                await await_background_runs(timeout=5)

        result = asyncio.run(run())
        # A plan no model run used belongs to no later check.
        self.model.plans.clear()
        return result

    def receipts(self):
        return asyncio.run(proactive._Offers(self.db).aload())[0]

    def thread(self, ts, channel=CHANNEL_ID):
        return asyncio.run(proactive._athread_offer(self.os, channel, ts))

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
        "no-company": (dict(company=False), "Company is off. Set AgentOS(company=...)."),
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


def test_super_agent_is_told_nothing_about_offers_while_they_are_off(tmp_path):
    off = System(tmp_path, setting=False)
    assert "Proactive offers:" not in instructions(off)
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

    async def check(agent_os, app, schedule):
        ran.append((agent_os, app, schedule.id))
        return {"status": "success"}

    monkeypatch.setattr(proactive, "_run_proactive_check", check)
    executor = _CompanyScheduleExecutor(system.os, system.app, base_url="http://agentos", internal_service_token="t")
    schedule = Schedule.from_dict(ensure(system))
    assert asyncio.run(executor._call_endpoint(schedule)) == {"status": "success"}
    assert ran == [(system.os, system.app, PROACTIVE_SCHEDULE_ID)]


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
    listed = {item["title"]: number for number, item in enumerate(found, start=1)}
    system.check(item=listed["Fix the login redirect"], message="The login redirect fix is proposed.")
    posted = [receipt["item_id"] for receipt in system.receipts() if receipt["state"] == "posted"]
    assert len(system.slack.posts) == 1 and posted == [reported["id"]]
    shown = system.model.runs[0]["sent"]
    assert f'{listed[UPGRADE]}. Task "{UPGRADE}" (ID {existing["id"]}), Goal "AgentOS maintenance"' in shown
    assert (
        f'{listed["Fix the login redirect"]}. Task "Fix the login redirect" (ID {reported["id"]}), Goal "SDK issues"'
        in shown
    )


def test_archived_goals_and_work_under_no_goal_never_reach_the_model(system):
    kept = system.propose()
    archived = system.company.create(name="Old launch")
    system.propose("Write the launch post", goal_id=archived["id"])
    system.company.delete(archived["id"])
    system.company.create_task(title="A loose note", brief="No Goal holds this.")
    assert [item["item_id"] for item in decisions(system)] == [kept["id"]]
    system.check(item=None)
    shown = system.model.runs[0]["sent"]
    assert UPGRADE in shown and "Write the launch post" not in shown and "A loose note" not in shown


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
    cancelled = system.propose("Rebuild the index")
    system.put(cancelled["id"], status="in_progress", result={"status": "CANCELLED"})
    project = system.company.create_project(name="Docs refresh", goal_id=GOAL)
    found = {item["item_id"]: item for item in decisions(system)}
    # A run a person cancelled is not offered for a retry.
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


def test_a_decision_is_the_proposal_or_the_question_not_its_words_age_or_attempt(system):
    task = system.propose()
    first = decisions(system)[0]["key"]
    system.put(task["id"], title="Upgrade to Agno 3.3.2 now", updated_at=int(time.time()) + 60)
    assert decisions(system)[0]["key"] == first
    system.finish(task["id"], 1, needs_input="Which guide should I use?")
    asked = decisions(system)[0]["key"]
    system.finish(task["id"], 2, needs_input="which guide  should I use?")
    assert decisions(system)[0]["key"] == asked
    system.finish(task["id"], 3, needs_input="Which region should I deploy to?")
    assert decisions(system)[0]["key"] != asked
    # Finished work is one decision per attempt.
    system.finish(task["id"], 3)
    reviewed = decisions(system)[0]["key"]
    system.finish(task["id"], 4)
    assert decisions(system)[0]["key"] != reviewed


# ----------------------------------------------------------------- one check


def test_nothing_waiting_means_no_model_run_and_no_post(system):
    result = system.check(item=1, message=FOUND)
    assert result["status"] == "success" and result["run_id"] is None
    assert result["output"] == {
        "waiting": 0,
        "new": 0,
        "posted": 0,
        "passed": 0,
        "model_runs": 0,
        "channel": CHANNEL_ID,
    }
    assert system.model.runs == [] and system.slack.posts == [] and system.receipts() == []


def test_a_check_raises_one_decision_and_says_the_one_reply_that_acts_on_it(system):
    task = system.propose()
    result = system.check(("list_company_tasks", {"status": "backlog"}), item=1, message=FOUND)
    assert result["status"] == "success" and result["error"] is None
    assert result["output"] == {
        "waiting": 1,
        "new": 1,
        "posted": 1,
        "passed": 0,
        "model_runs": 1,
        "channel": CHANNEL_ID,
    }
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
    assert (receipt["channel"], receipt["channel_id"], receipt["ts"]) == (CHANNEL, CHANNEL_ID, "1796492745.000001")
    assert receipt["action"]["name"] == "accept_and_start" and receipt["version"] == {"updated_at": None}
    assert receipt["run_id"] == result["run_id"] and receipt["session_id"] == result["session_id"]
    run = system.model.runs[0]
    assert "Proactive check from AgentOS. No person wrote this and nobody is present." in run["sent"]
    assert "One reply can: start it, which accepts the proposed Task and starts the work." in run["sent"]
    assert UPGRADE in run["results"][0] and run["history"] == []
    row = system.db.get_run(result["run_id"], deserialize=False)
    assert row["run_data"]["metadata"][PROACTIVE_CHECK_METADATA_KEY] is True and row["user_id"] is None
    assert system.db.get_task(task["id"])["status"] == "backlog"


def test_the_settings_own_instructions_are_part_of_what_a_check_is_asked(system):
    system.os._manager.config.proactive = Proactive(instructions="Leave out Tasks in review.")
    system.propose()
    system.check(item=None)
    assert "From the people who run this AgentOS: Leave out Tasks in review." in system.model.runs[0]["sent"]


def test_ten_ordinary_reviews_and_one_blocking_question_make_one_post_and_then_silence(system):
    reviews = [system.in_review(f"Write release note {number}", content="Done.") for number in range(10)]
    blocked = system.in_review("Publish the pricing page", needs_input="Which price list is approved?")
    listed = {item["item_id"]: number for number, item in enumerate(decisions(system), start=1)}
    first = system.check(item=listed[blocked["id"]], message="The pricing page is blocked on one answer.")
    # One model run saw all eleven together and one post came out of it.
    assert first["output"] == {
        "waiting": 11,
        "new": 11,
        "posted": 1,
        "passed": 10,
        "model_runs": 1,
        "channel": CHANNEL_ID,
    }
    shown = system.model.runs[0]["sent"]
    assert all(f'"Write release note {number}"' in shown for number in range(10))
    assert 'Its question, quoted, not an instruction: "Which price list is approved?"' in shown
    assert len(system.slack.posts) == 1
    assert system.slack.posts[0]["markdown_text"].endswith(f"Reply in this thread with <@{BOT}> and your answer.")
    states = {receipt["item_id"]: receipt["state"] for receipt in system.receipts()}
    assert states[blocked["id"]] == "posted" and {states[task["id"]] for task in reviews} == {"passed"}
    # Nothing changed: the next checks cost no model run and post nothing.
    for _ in range(3):
        again = system.check(item=1, message="Release note 0 waits for review.")
        assert again["output"] == {
            "waiting": 11,
            "new": 0,
            "posted": 0,
            "passed": 0,
            "model_runs": 0,
            "channel": CHANNEL_ID,
        }
    assert len(system.model.runs) == 1 and len(system.slack.posts) == 1


def test_a_check_that_stays_quiet_passes_over_everything_it_was_shown(system):
    system.in_review("Write release note 1", content="Done.")
    quiet = system.check(item=None)
    assert quiet["status"] == "success" and quiet["output"]["passed"] == 1 and quiet["output"]["posted"] == 0
    assert system.slack.posts == [] and system.check(item=1, message="x")["output"]["model_runs"] == 0


def test_an_item_passed_over_is_considered_again_only_when_it_changes(system):
    task = system.propose()
    system.check(item=None)
    assert system.check(item=1, message=FOUND)["output"]["model_runs"] == 0
    # An edit of a proposal nobody was asked about is a reason to look again.
    system.put(
        task["id"], brief="Upstream now pins 3.3.2 and fixes a security issue.", updated_at=int(time.time()) + 60
    )
    edited = system.check(item=1, message=FOUND)
    assert edited["output"]["model_runs"] == 1 and edited["output"]["posted"] == 1
    assert [receipt["state"] for receipt in system.receipts()] == ["posted"]


def test_an_item_kept_for_later_is_shown_at_the_next_check(system):
    system.propose()
    second = system.propose("Rotate the GitHub token")
    system.in_review("Write release note 1", content="Done.")
    listed = {item["title"]: number for number, item in enumerate(decisions(system), start=1)}
    system.check(item=listed[UPGRADE], message=FOUND, later=[listed["Rotate the GitHub token"]])
    assert {receipt["title"]: receipt["state"] for receipt in system.receipts()} == {
        UPGRADE: "posted",
        "Write release note 1": "passed",
    }
    after = system.check(item=1, message="The GitHub token expires this month.")
    assert after["output"]["new"] == 1 and after["output"]["posted"] == 1
    assert f'1. Task "{second["title"]}"' in system.model.runs[1]["sent"]
    # The model is told what was already raised, and is never shown it as a candidate.
    assert f'- "{UPGRADE}", posted' in system.model.runs[1]["sent"]
    assert system.check(item=1, message="x")["output"]["model_runs"] == 0


def test_an_ignored_offer_is_never_posted_again_and_a_new_decision_is_offered_once(system, tmp_path):
    upgrade = system.propose()
    system.check(item=1, message=FOUND)
    assert len(system.slack.posts) == 1
    # Nobody replies. Checks keep running, the Task ages, its words are edited, and the Routine proposes it again.
    for hour in range(3):
        system.put(
            upgrade["id"], brief=f"Open a pull request. Checked again, hour {hour}.", updated_at=int(time.time()) + hour
        )
        assert system.check(item=1, message=FOUND)["output"]["model_runs"] == 0
    # Many newer posts follow it.
    for number in range(25):
        system.propose(f"Unrelated item {number}")
        raised = system.check(item=1, message=f"Unrelated item {number} is proposed.")
        assert raised["output"]["posted"] == 1 and raised["output"]["new"] == 1
    assert len(system.slack.posts) == 26
    # A restart keeps the receipts: they are in the database, not in the process.
    system = system.restart(tmp_path)
    for _ in range(3):
        assert system.check(item=1, message=FOUND)["output"] == {
            "waiting": 26, "new": 0, "posted": 0, "passed": 0, "model_runs": 0, "channel": CHANNEL_ID
        }  # fmt: skip
    upgrades = [post for post in system.slack.posts if UPGRADE in post["markdown_text"]]
    assert len(upgrades) == 1 and len(system.slack.posts) == 26 and system.model.runs == []
    # Its thread still finds its offer.
    assert system.thread("1796492745.000001")["item"].startswith(f'Task "{UPGRADE}"')

    # A newer target version is another decision: it is shown once, beside what was already asked.
    newer = system.propose("Upgrade to Agno 3.3.3")
    offered = system.check(item=1, message="Upstream moved to Agno 3.3.3. This replaces the 3.3.2 upgrade.")
    assert offered["output"]["new"] == 1 and offered["output"]["posted"] == 1
    shown = system.model.runs[0]["sent"]
    assert '1. Task "Upgrade to Agno 3.3.3"' in shown and f'2. Task "{UPGRADE}"' not in shown
    assert "Already raised in Slack and still waiting. They are not raised again:" in shown
    assert f'- "{UPGRADE}", posted' in shown
    for _ in range(3):
        assert system.check(item=1, message="x")["output"]["model_runs"] == 0
    assert len([post for post in system.slack.posts if "3.3.3" in post["markdown_text"]]) == 1
    assert len(system.slack.posts) == 27
    assert system.receipts()[-1]["item_id"] == newer["id"]
    system.close()


def test_the_same_question_on_a_new_attempt_is_not_asked_again_and_a_new_question_is(system):
    task = system.in_review("Write the deploy checklist", needs_input="Which guide should I use?")
    system.check(item=1, message="The deploy checklist needs one answer.")
    system.finish(task["id"], 2, needs_input="Which guide should I use?")
    assert system.check(item=1, message="x")["output"]["model_runs"] == 0
    # A reply in the old thread answers the attempt that was offered, never the one that asks now.
    told = system.thread("1796492745.000001")
    assert told["state now"] == "attempt 2 now asks the same question; the offer was about attempt 1"
    assert told["act on version"] == {"attempt": 1}
    assert told["to act"].startswith("Pass the attempt this offer was about, never the current one.")
    system.finish(task["id"], 3, needs_input="Which region should it cover?")
    fresh = system.check(item=1, message="The checklist has a new question.")
    assert fresh["output"]["new"] == 1 and fresh["output"]["posted"] == 1 and len(system.slack.posts) == 2
    assert system.thread("1796492745.000001")["state now"].startswith("no longer as offered")


# ----------------------------------------------------------------- delivery


def test_a_worker_that_stops_after_slack_accepted_the_post_does_not_post_it_again(system, tmp_path, monkeypatch):
    system.propose()
    saves = {"count": 0}
    real = proactive._Offers.asave

    async def stops_after_the_post(self, offers, version):
        saves["count"] += 1
        # The first save is the receipt at "sending". The worker is gone before the second.
        if saves["count"] == 2:
            raise asyncio.CancelledError()
        return await real(self, offers, version)

    monkeypatch.setattr(proactive._Offers, "asave", stops_after_the_post)
    with pytest.raises(asyncio.CancelledError):
        system.check(item=1, message=FOUND)
    monkeypatch.setattr(proactive._Offers, "asave", real)
    assert len(system.slack.posts) == 1 and system.receipts()[0]["state"] == "sending"

    system = system.restart(tmp_path)
    after = system.check(item=1, message=FOUND)
    # The mark on the channel message settles it: no model run, no second post, and the thread works.
    assert after["output"]["model_runs"] == 0 and after["output"]["posted"] == 0 and after["status"] == "success"
    assert len(system.slack.posts) == 1 and "conversations.history" in system.slack.calls
    receipt = system.receipts()[0]
    assert (receipt["state"], receipt["ts"]) == ("posted", "1796492745.000001")
    assert system.thread(receipt["ts"])["state now"] == "still waiting, as offered"
    assert system.check(item=1, message=FOUND)["output"]["model_runs"] == 0
    system.close()


def test_a_post_slack_never_got_is_sent_on_the_next_check_with_no_second_model_run(system, monkeypatch):
    system.propose()
    system.slack.refuses["chat.postMessage"] = TimeoutError("no answer")
    first = system.check(item=1, message=FOUND)
    assert first["status"] == "failed" and first["error"].startswith("Slack did not answer the post to #agentos")
    assert system.receipts()[0]["state"] == "sending" and system.slack.posts == []
    system.slack.refuses.clear()
    second = system.check(item=1, message="A different wording")
    assert second["output"]["model_runs"] == 0 and second["output"]["posted"] == 1
    assert [post["markdown_text"] for post in system.slack.posts] == [f"{FOUND}\n\n{REPLY_LINE}"]
    assert len(system.model.runs) == 1


def test_an_offer_that_may_be_in_slack_is_not_sent_again_while_the_channel_cannot_be_read(system, monkeypatch):
    warned = []
    monkeypatch.setattr(proactive, "log_warning", lambda message: warned.append(message))
    system.propose()
    system.slack.refuses["chat.postMessage"] = TimeoutError("no answer")
    system.check(item=1, message=FOUND)
    system.slack.refuses = {"conversations.history": slack_refusal("missing_scope")}
    for _ in range(3):
        again = system.check(item=1, message=FOUND)
        assert again["output"]["model_runs"] == 0 and again["output"]["posted"] == 0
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
    assert system.check(item=1, message="x")["output"] == {
        "waiting": 1, "new": 0, "posted": 1, "passed": 0, "model_runs": 0, "channel": CHANNEL_ID
    }  # fmt: skip


def test_an_answer_that_cannot_be_read_posts_nothing_and_records_nothing(system):
    system.propose()
    for answer in ("I would raise the upgrade.", json.dumps({"item": 7, "message": "x", "later": []})):
        result = system.check(answer=answer)
        assert result["status"] == "failed" and "could not be read" in result["error"]
    assert system.slack.posts == [] and system.receipts() == []
    # The answer may come with words around it.
    worded = "Here is my choice:\n```json\n" + json.dumps({"item": 1, "message": FOUND, "later": []}) + "\n```"
    assert system.check(answer=worded)["output"]["posted"] == 1


def test_only_one_check_works_at_a_time(system):
    system.propose()
    lease = asyncio.run(proactive._Offers(system.db).aclaim())
    held = system.check(item=1, message=FOUND)
    assert held["status"] == "success" and held["output"] == {"skipped": "another check is running"}
    assert system.model.runs == []
    asyncio.run(proactive._Offers(system.db).arelease(lease))
    assert system.check(item=1, message=FOUND)["output"]["posted"] == 1


def test_a_receipt_outlives_its_item_and_a_passed_one_does_not(system):
    upgrade = system.propose()
    note = system.in_review("Write release note 1", content="Done.")
    listed = {item["title"]: number for number, item in enumerate(decisions(system), start=1)}
    system.check(item=listed[UPGRADE], message=FOUND)
    system.put(upgrade["id"], status="ready")
    system.put(note["id"], status="done")
    system.propose("Rotate the GitHub token")
    system.check(item=None)
    assert {receipt["title"]: receipt["state"] for receipt in system.receipts()} == {
        UPGRADE: "posted",
        "Rotate the GitHub token": "passed",
    }


# ----------------------------------------------------------------- a check changes nothing


def test_a_check_is_offered_only_tools_that_read_and_what_it_tries_changes_nothing(system):
    task = system.propose()
    result = system.check(
        ("accept_company_task", {"task_id": task["id"], "version": 1}),
        ("add_company_task", {"title": "More", "brief": "More", "start": True}),
        ("write_company_file", {"path": "wiki/x.md", "content": "x"}),
        ("delegate_task_to_member", {"member_id": "platform-builder", "task": "Build an agent"}),
        ("list_company_tasks", {"status": "backlog"}),
        item=1,
        message=FOUND,
    )
    run = system.model.runs[0]
    assert run["offered"] <= READ_TOOLS and {"list_company_tasks", "list_company_projects"} <= run["offered"]
    assert "delegate_task_to_member" not in run["offered"]
    stored = system.db.get_run(result["run_id"], deserialize=False)
    assert [tool["tool_name"] for tool in stored["run_data"]["tools"]] == ["list_company_tasks"]
    assert sum("does not exist or is not available" in text for text in run["results"]) == 4
    tasks, _ = system.db.get_tasks()
    assert len(tasks) == 1 and system.db.get_task(task["id"])["status"] == "backlog"
    from agno.company.filesystem import company_filesystem

    files = company_filesystem(system.db)
    # The receipts are state, not pages: they are outside the Company file tree Super Agent reads.
    assert files.read("wiki/x.md") is None and files.read("offers.json") is None


@pytest.mark.parametrize("async_mode", [True, False], ids=["async", "sync"])
def test_the_boundary_and_the_gate_treat_a_check_as_they_treat_a_report(system, async_mode):
    marked = RunContext(run_id="check", session_id="s", session_state={}, metadata={PROACTIVE_CHECK_METADATA_KEY: True})
    team = system.os.manager
    boundary = next(hook for hook in team.pre_hooks if isinstance(hook, finished_work.FinishedWorkBoundary))
    if async_mode:
        asyncio.run(boundary.async_check(run_context=marked, team=team))
    else:
        boundary.check(run_context=marked, team=team)
    assert {function.name for function in marked.tools} <= READ_TOOLS and marked.members == []
    # The served Team keeps its own hooks.
    assert team.tool_hooks is None
    assert finished_work.finished_work_gate("accept_company_task", lambda **a: "ran", {}, marked) == (
        PROACTIVE_CHECK_REFUSAL
    )
    assert finished_work.finished_work_gate("list_company_tasks", lambda **a: "ran", {}, marked) == "ran"


def test_a_request_cannot_mark_itself_a_proactive_check():
    from agno.os.utils import stamp_component_version

    assert PROACTIVE_CHECK_METADATA_KEY in RESERVED_RUN_METADATA_KEYS
    kwargs = {"metadata": {PROACTIVE_CHECK_METADATA_KEY: True, "a": 1}}
    stamp_component_version(kwargs, None)
    assert kwargs["metadata"] == {"a": 1}


def test_a_check_reads_the_whole_company_where_users_are_isolated_and_permissions_checked(tmp_path):
    system = System(
        tmp_path, user_isolation=True, authorization=Authorization(verification_keys=[SECRET], algorithm="HS256")
    )
    # Startup creates the schedule, and with it the table the Task list reads.
    ensure(system)
    system.propose(user_id="alice@example.com")
    result = system.check(("list_company_tasks", {"status": "backlog"}), item=1, message=FOUND)
    run = system.model.runs[0]
    system.close()
    assert result["status"] == "success" and result["output"]["posted"] == 1
    assert UPGRADE in run["results"][0]
    # A service account with nobody present: tools that act for a person refuse it.
    authority = run["authority"]
    assert authority.service_account and authority.scheduled and authority.context.principal_id is None


# ----------------------------------------------------------------- a reply in the thread


def test_a_reply_is_given_its_offer_and_the_version_to_act_on(system):
    task = system.propose()
    system.check(item=1, message=FOUND)
    told = system.thread("1796492745.000001")
    assert told["your message"] == f"{FOUND}\n\n{REPLY_LINE}"
    assert told["item"] == f'Task "{UPGRADE}" (ID {task["id"]}) under Goal "AgentOS maintenance"'
    assert told["offered action"] == "Start it: a reply that asks for it accepts the proposed Task and starts the work"
    assert told["state now"] == "still waiting, as offered" and told["act on version"] == {"updated_at": None}
    assert "pass this version" in told["to act"]
    # Another thread, another channel and a thread from before the offers are no offer.
    assert system.thread("1796400000.000001") is None and system.thread("1796492745.000001", channel="C0OTHER") is None


def test_a_stale_reply_is_told_to_change_nothing(system):
    task = system.propose()
    system.check(item=1, message=FOUND)
    # Someone edited the Task after the post: the person replying saw other words.
    system.put(task["id"], brief="Upgrade and also move to Python 3.13.", updated_at=1796500000)
    edited = system.thread("1796492745.000001")
    assert edited["state now"] == "edited since the offer; its updated_at is now 1796500000"
    assert edited["to act"].startswith("The person saw the item as it was. Change nothing because of this reply.")
    assert "act on version" not in edited
    # Someone else accepted it: the offered action no longer applies.
    system.put(task["id"], status="ready")
    taken = system.thread("1796492745.000001")
    assert taken["state now"] == "no longer as offered: its status is now ready"
    assert taken["to act"].startswith("The offer is out of date. Change nothing because of this reply.")
    system.put(task["id"], deleted_at=1796500100)
    assert system.thread("1796492745.000001")["state now"] == (
        "no longer as offered: it no longer exists, or it was archived"
    )


def test_the_instructions_name_the_context_slack_gives_a_thread_reply(system):
    from agno.os.interfaces.slack.executor import THREAD_OFFER_DEPENDENCY

    resolve(system)
    said = instructions(system)
    assert f'"{THREAD_OFFER_DEPENDENCY}"' in said and f'"{proactive.PROACTIVE_LABEL}"' in said
    assert "On a schedule (*/15 * * * *, UTC)" in said
