"""On a schedule Super Agent is asked what needs the company's attention, and its answer is posted to Slack
only when it has something to say."""

import asyncio
import json
from types import SimpleNamespace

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
from agno.os.manager.prompts import PROACTIVE_INSTRUCTIONS
from agno.registry import Registry
from agno.run import RunContext
from agno.run.authorization import PROACTIVE_CHECK_REFUSAL, current_authorization
from agno.run.background import await_background_runs
from tests.unit.os.test_mini_agent_tasks import ScriptedModel

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

SECRET = "proactive-tests-secret-at-least-32-bytes"
# The names the AgentOS template ships with.
CHANNEL = "#agentos"
GOAL = "this-agentos"
UPGRADE = "Upgrade to Agno 3.3.1"
FOUND = f"**{UPGRADE}** is proposed and waits for someone to accept it."
CONFIG = Proactive(cron="0 9-18 * * 1-5", timezone="Europe/London", channel=CHANNEL)


class Checker(ScriptedModel):
    """Super Agent's model. Each run calls its planned tools, then gives its planned reply."""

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
                    "system": "\n".join(str(m.content) for m in messages if m.role == "system"),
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
    """A Slack interface as a check uses it: what it serves, its prefix, and a client that records each post."""

    type = "slack"

    def __init__(self, team, prefix="/slack", markdown=True):
        self.team, self.prefix = team, prefix
        self.posts: list = []
        self.refuses = None
        self.ctx = SimpleNamespace(markdown=markdown, unfurl_links=True, unfurl_media=False, web=lambda: self)

    async def astart(self):
        pass

    async def aclose(self):
        pass

    async def chat_postMessage(self, **message):
        if self.refuses:
            raise RuntimeError(self.refuses)
        self.posts.append(message)
        return {"ok": True, "channel": "C0AGENTOS", "ts": f"1796492745.00010{len(self.posts)}"}


class System:
    """An AgentOS with Company, Super Agent and the template's Goal, with Slack attached unless told not to."""

    def __init__(self, tmp_path, config=CONFIG, slack=True, scheduler=True, company=True, **os_settings):
        self.db = SqliteDb(db_file=str(tmp_path / "os.db"))
        self.model = Checker()
        self.os = AgentOS(
            id="proactive",
            db=self.db,
            registry=Registry(),
            manager=OSManager(model=self.model, access_docs=False, proactive=config),
            scheduler=scheduler,
            telemetry=False,
            **({"company": CompanyConfig()} if company else {}),
            **os_settings,
        )
        self.app = self.os.get_app()
        # The lifespans publish the app to Super Agent's tools; these tests have no lifespan.
        self.os._manager_app = self.os._company_app = self.app
        self.slack = FakeSlack(self.os.manager)
        if slack:
            self.os.interfaces.append(self.slack)
        self.company = CompanyManager(self.db) if company else None
        if company:
            self.company.create(
                id=GOAL,
                name="AgentOS maintenance",
                objective="Keep this AgentOS up to date with its upstream template.",
            )

    def propose(self, title=UPGRADE, **fields):
        return self.company.create_task(title=title, goal_id=GOAL, brief="Open a pull request.", **fields)

    def check(self, *calls, reply=proactive.NOTHING):
        """One proactive check, as the schedule runs it: Super Agent calls the planned tools, then replies."""
        self.model.plans.append((list(calls), reply))

        async def run():
            try:
                return await proactive._run_proactive_check(self.os, self.app, SimpleNamespace(timeout_seconds=30))
            finally:
                await await_background_runs(timeout=5)

        return asyncio.run(run())

    def run_row(self, result):
        return self.db.get_run(result["run_id"], deserialize=False)

    def close(self):
        self.db.close()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    finished_work._latest_run.clear()
    monkeypatch.setattr(proactive, "_POLL_SECONDS", 0.01)
    # The scripted model stands in for a provider that is sent the message before the person's.
    monkeypatch.setattr(linked_work, "_delivers", lambda model: True)
    yield


@pytest.fixture
def system(tmp_path):
    value = System(tmp_path)
    yield value
    value.close()


# ----------------------------------------------------------------- the setting


def test_proactive_is_off_unless_configured_and_refuses_values_that_cannot_run():
    assert OSManager().proactive is None
    assert CONFIG.interface is None and CONFIG.instructions is None
    assert Proactive(cron="0 9 * * *", channel="C0AGENTOS").timezone == "UTC"
    for wrong in (
        {"cron": "every hour", "channel": CHANNEL},
        {"cron": "", "channel": CHANNEL},
        {"cron": "0 9 * * *", "channel": CHANNEL, "timezone": "Europe/Atlantis"},
    ):
        with pytest.raises(ValueError):
            Proactive(**wrong)
    with pytest.raises(TypeError):
        Proactive(cron="0 9 * * *", channel=7)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        OSManager(proactive="0 9 * * *")  # type: ignore[arg-type]


@pytest.mark.parametrize("unset", [None, "", "  "])
def test_a_channel_that_is_not_set_leaves_the_checks_off_and_agentos_starts(tmp_path, monkeypatch, unset):
    from fastapi.testclient import TestClient

    from agno.os import app as os_app
    from agno.utils import log

    said, warned = [], []
    monkeypatch.setattr(os_app, "log_info", lambda message: said.append(message))
    monkeypatch.setattr(log.logger, "warning", lambda *args, **kwargs: warned.append(args))
    # The template reads the channel from the environment, where it may be missing or empty.
    config = Proactive(cron="0 9-18 * * 1-5", timezone="Europe/London", channel=unset)
    assert config.channel is None
    system = System(tmp_path, config=config)
    with TestClient(system.app) as client:
        assert client.get("/health").status_code == 200
        stored = system.db.get_schedule(PROACTIVE_SCHEDULE_ID)
    result = system.check(reply=FOUND)
    told = instructions(system)
    system.close()
    assert [message for message in said if "proactive" in message] == [
        "Super Agent's proactive checks are off until a channel is set: Proactive(channel=...)."
    ]
    assert stored is None and system.slack.posts == [] and "Proactive checks:" not in told
    assert result["status"] == "failed" and system.model.runs == []
    assert not [args for args in warned if "roactive" in str(args)]


def test_a_channel_taken_away_switches_the_schedule_off(system):
    ensure(system)
    system.os._manager.config.proactive = Proactive(cron=CONFIG.cron, timezone=CONFIG.timezone, channel="")
    off = ensure(system)
    assert not off["enabled"] and off["disabled_reason"] == "proactive_off"
    system.os._manager.config.proactive = CONFIG
    assert ensure(system)["enabled"]


def test_a_check_posts_through_the_slack_interface_that_serves_super_agent(system):
    other = FakeSlack(team=object(), prefix="/slack/support")
    second = FakeSlack(system.os.manager, prefix="/slack/ops")
    system.os.interfaces[:] = [other, system.slack, second]
    assert proactive._slack_interface(system.os, CONFIG) is system.slack
    named = Proactive(cron=CONFIG.cron, channel=CHANNEL, interface="/slack/ops")
    assert proactive._slack_interface(system.os, named) is second
    # One that serves another team is never used: a reply in the thread would not reach Super Agent.
    wrong = Proactive(cron=CONFIG.cron, channel=CHANNEL, interface="/slack/support")
    assert proactive._slack_interface(system.os, wrong) is None
    system.os.interfaces[:] = [other]
    assert proactive._slack_interface(system.os, CONFIG) is None


def test_a_configured_check_says_what_it_still_waits_for(tmp_path):
    ready = System(tmp_path / "ready")
    no_slack = System(tmp_path / "no-slack", slack=False)
    no_company = System(tmp_path / "no-company", company=False)
    no_scheduler = System(tmp_path / "no-scheduler", scheduler=False)
    unset = System(tmp_path / "unset", config=None, slack=False)
    try:
        assert proactive._off_reason(ready.os) is None
        assert proactive._off_reason(no_slack.os).startswith("Slack is configured")
        assert proactive._off_reason(no_company.os).startswith("Company is on")
        assert proactive._off_reason(no_scheduler.os).startswith("the scheduler is on")
        # Nothing is waited for when it was never asked for.
        assert proactive._off_reason(unset.os) is None
    finally:
        for built in (ready, no_slack, no_company, no_scheduler, unset):
            built.close()


def test_startup_says_once_that_checks_wait_for_slack_and_agentos_still_starts(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from agno.os import app as os_app

    said = []
    monkeypatch.setattr(os_app, "log_info", lambda message: said.append(message))
    system = System(tmp_path, slack=False)
    with TestClient(system.app):
        stored = system.db.get_schedule(PROACTIVE_SCHEDULE_ID)
    system.close()
    waits = [message for message in said if "proactive" in message]
    assert waits == [
        "Super Agent's proactive checks are off until Slack is configured: "
        "a Slack interface with team=agent_os.manager."
    ]
    assert stored is None


# ----------------------------------------------------------------- the schedule


def ensure(system):
    return asyncio.run(proactive._ensure_proactive_schedule(system.os))


def test_the_schedule_is_created_and_kept_in_step_with_the_setting(system):
    row = ensure(system)
    assert (row["id"], row["cron_expr"], row["timezone"]) == (PROACTIVE_SCHEDULE_ID, "0 9-18 * * 1-5", "Europe/London")
    assert row["enabled"] and row["user_id"] is None and row["next_run_at"]
    # It carries no message: fired as a plain schedule it starts nothing.
    assert row["endpoint"] == "/teams/superagent/runs" and not row["payload"]
    assert ensure(system)["updated_at"] == row["updated_at"]
    system.os._manager.config.proactive = Proactive(cron="30 8 * * *", timezone="America/New_York", channel=CHANNEL)
    changed = ensure(system)
    assert (changed["cron_expr"], changed["timezone"]) == ("30 8 * * *", "America/New_York")
    assert changed["next_run_at"] != row["next_run_at"]
    schedules, _ = system.db.get_schedules()
    assert [schedule["id"] for schedule in schedules] == [PROACTIVE_SCHEDULE_ID]


def test_the_schedule_is_switched_off_with_the_setting_and_comes_back_with_it(system):
    ensure(system)
    system.os.interfaces.clear()
    off = ensure(system)
    assert not off["enabled"] and off["disabled_reason"] == "proactive_off"
    system.os.interfaces.append(system.slack)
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


# ----------------------------------------------------------------- what a check is asked


def test_the_first_check_is_asked_what_needs_attention_and_told_where_its_answer_goes():
    said = proactive._check_input(CONFIG, [])
    assert said.startswith("Proactive check from AgentOS. No person wrote this and nobody is present.")
    assert "What needs the attention of the company right now?" in said
    assert f"posted as it is to the Slack channel {CHANNEL}" in said
    assert "Change nothing" in said and "Already posted" not in said
    assert said.endswith("If nothing needs attention, answer with exactly: NOTHING")


def test_a_later_check_is_shown_the_last_five_posts_as_quotes():
    posted = [{"at": 1796634000 + hour * 3600, "text": f"Post {hour}\nsecond line"} for hour in range(7)]
    said = proactive._check_input(CONFIG, posted)
    assert "Post 0" not in said and "Post 1\n" not in said
    # Each line of an earlier post is a quote, and the time is the setting's timezone.
    assert "Posted 2026-12-07 11:00:\n> Post 2\n> second line" in said
    assert said.count("Posted 2026-12-07") == 5
    assert "Do not repeat an item unless it changed since." in said
    assert said.endswith("or nothing is new since those messages, answer with exactly: NOTHING")
    long = proactive._check_input(CONFIG, [{"at": 1796634000, "text": "x" * 5000}])
    assert "x" * 1500 + "..." in long and "x" * 1501 not in long


def test_the_settings_own_instructions_are_part_of_what_a_check_is_asked():
    config = Proactive(cron=CONFIG.cron, channel=CHANNEL, instructions="Leave out Tasks in review.")
    assert "From the people who run this AgentOS: Leave out Tasks in review." in proactive._check_input(config, [])


@pytest.mark.parametrize("answer", ["NOTHING", " nothing. ", "**NOTHING**", "`NOTHING`", "Nothing!", "", None])
def test_an_answer_of_nothing_in_any_dress_posts_nothing(answer):
    assert proactive._is_nothing(answer)


@pytest.mark.parametrize("answer", [FOUND, "Nothing new, but the upgrade still waits.", "NOTHING to add: see above"])
def test_any_other_answer_is_something_to_post(answer):
    assert not proactive._is_nothing(answer)


# ----------------------------------------------------------------- a check, end to end


def test_a_check_posts_what_it_found_and_the_next_check_stays_quiet(system):
    task = system.propose()
    first = system.check(("list_company_tasks", {"status": "backlog"}), reply=FOUND)
    assert first["status"] == "success" and first["error"] is None
    assert first["output"] == {"content": FOUND, "posted": True, "channel": "C0AGENTOS", "ts": "1796492745.000101"}
    # Posted once, at the top level of the configured channel, as the markdown Super Agent wrote.
    assert system.slack.posts == [
        {"channel": CHANNEL, "markdown_text": FOUND, "unfurl_links": True, "unfurl_media": False}
    ]
    run = system.model.runs[0]
    assert UPGRADE in run["results"][0]
    assert "nobody. A schedule started this run, and the schedule names no user." in run["sent"]
    assert run["history"] == []
    row = system.run_row(first)
    assert row["run_data"]["metadata"][PROACTIVE_CHECK_METADATA_KEY] is True and row["user_id"] is None

    second = system.check()
    assert second["status"] == "success" and second["output"] == {"content": "NOTHING", "posted": False}
    assert len(system.slack.posts) == 1
    # A conversation of its own, shown what the first one posted.
    assert second["session_id"] != first["session_id"] and system.model.runs[1]["history"] == []
    assert "Already posted to the channel, oldest first." in system.model.runs[1]["sent"]
    assert f"> {FOUND}" in system.model.runs[1]["sent"]
    assert system.db.get_task(task["id"])["status"] == "backlog"


def test_the_log_of_posts_keeps_the_latest_twenty(system):
    log = proactive._PostedLog(system.db)

    async def fill():
        for number in range(23):
            await log.aappend({"at": number, "channel": "C0AGENTOS", "ts": str(number), "text": f"Post {number}"})
        return await log.aread()

    kept = asyncio.run(fill())
    assert [entry["text"] for entry in kept] == [f"Post {number}" for number in range(3, 23)]
    # The log is state, not a page: it is outside the Company file tree Super Agent reads.
    from agno.company.filesystem import company_filesystem

    assert company_filesystem(system.db).read("posted.md") is None


def test_a_check_is_offered_only_tools_that_read_and_what_it_tries_changes_nothing(system):
    task = system.propose()
    result = system.check(
        ("accept_company_task", {"task_id": task["id"], "version": 1}),
        ("add_company_task", {"title": "More", "brief": "More", "start": True}),
        ("write_company_file", {"path": "wiki/x.md", "content": "x"}),
        ("delegate_task_to_member", {"member_id": "platform-builder", "task": "Build an agent"}),
        ("list_company_tasks", {"status": "backlog"}),
        reply=FOUND,
    )
    run = system.model.runs[0]
    assert run["offered"] <= READ_TOOLS and {"list_company_tasks", "list_company_projects"} <= run["offered"]
    assert "delegate_task_to_member" not in run["offered"]
    assert [tool["tool_name"] for tool in system.run_row(result)["run_data"]["tools"]] == ["list_company_tasks"]
    assert sum("does not exist or is not available" in text for text in run["results"]) == 4
    tasks, _ = system.db.get_tasks()
    assert len(tasks) == 1 and system.db.get_task(task["id"])["status"] == "backlog"
    assert company_file(system, "wiki/x.md") is None


def company_file(system, path):
    from agno.company.filesystem import company_filesystem

    return company_filesystem(system.db).read(path)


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
    result = system.check(("list_company_tasks", {"status": "backlog"}), reply=FOUND)
    run = system.model.runs[0]
    system.close()
    assert result["status"] == "success" and result["output"]["posted"] is True
    assert UPGRADE in run["results"][0]
    # A service account with nobody present: tools that act for a person refuse it.
    authority = run["authority"]
    assert authority.service_account and authority.scheduled and authority.context.principal_id is None


def test_a_post_slack_refuses_fails_the_run_and_is_not_recorded_as_posted(system):
    system.propose()
    system.slack.refuses = "channel_not_found"
    result = system.check(reply=FOUND)
    assert result["status"] == "failed" and result["output"] == {"content": FOUND, "posted": False}
    assert result["error"] == f"Slack refused the post to {CHANNEL}: channel_not_found"
    # Nothing was posted, so the next check is not told it was.
    system.slack.refuses = None
    system.check(reply=FOUND)
    assert "Already posted" not in system.model.runs[1]["sent"] and len(system.slack.posts) == 1


def test_a_long_answer_and_plain_text_delivery_use_the_text_field(system):
    system.propose()
    system.slack.ctx.markdown = False
    system.check(reply=FOUND)
    assert system.slack.posts[0]["text"] == FOUND and system.slack.posts[0]["parse"] == "none"
    system.slack.ctx.markdown = True
    system.check(reply="x" * 12001)
    assert system.slack.posts[1]["text"] == "x" * 12001 and "markdown_text" not in system.slack.posts[1]


def test_a_check_that_is_not_configured_fails_without_running(tmp_path):
    system = System(tmp_path, slack=False)
    result = system.check(reply=FOUND)
    system.close()
    assert result["status"] == "failed" and result["run_id"] is None
    assert result["error"] == "Proactive checks are not configured on this AgentOS"
    assert system.model.runs == []


# ----------------------------------------------------------------- what Super Agent is told


def instructions(system):
    return "\n".join(system.os.manager.instructions(RunContext(run_id="r", session_id="s", user_id="alice")))


def test_super_agent_is_told_about_the_checks_only_while_they_can_run(tmp_path):
    system = System(tmp_path)
    said = PROACTIVE_INSTRUCTIONS.format(channel=CHANNEL)
    assert f"posts any other answer to the Slack\n  channel {CHANNEL}" in said
    assert said in instructions(system)
    system.os.interfaces.clear()
    assert "Proactive checks:" not in instructions(system)
    system.close()
    unset = System(tmp_path / "unset", config=None)
    assert "Proactive checks:" not in instructions(unset)
    unset.close()


def test_the_instructions_name_the_context_slack_gives_a_thread_reply():
    from agno.os.interfaces.slack.executor import THREAD_PARENT_DEPENDENCY

    assert f'"{THREAD_PARENT_DEPENDENCY}"' in PROACTIVE_INSTRUCTIONS
    assert f'starts\n  with "{proactive.PROACTIVE_LABEL}"' in PROACTIVE_INSTRUCTIONS
