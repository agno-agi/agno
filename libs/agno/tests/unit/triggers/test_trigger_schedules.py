"""A Schedule trigger is a row in the schedules table that the scheduler fires."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.scheduler import ScheduleManager
from agno.triggers import Schedule, Trigger
from agno.triggers.runtime import NOT_DECLARED_REASON, adeclare_schedules


def digest(cron: str = "0 9 * * *", name: str = "daily-digest") -> Trigger:
    return Trigger(name=name, on=Schedule(cron, timezone="Europe/London"), agent="digest", input="Write the digest.")


async def test_a_schedule_trigger_is_stored_as_a_schedule_for_its_target(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "schedules.db"))

    await adeclare_schedules(db, [digest()], "os-1")

    (schedule,) = ScheduleManager(db).list_all()
    assert schedule.name == "daily-digest" and schedule.cron_expr == "0 9 * * *"
    assert schedule.timezone == "Europe/London" and schedule.enabled
    assert schedule.endpoint == "/agents/digest/runs" and schedule.method == "POST"
    assert schedule.payload["message"] == "Write the digest."
    assert schedule.managed_by == "trigger:os-1" and schedule.user_id is None


async def test_declaring_again_updates_the_schedule_and_keeps_one_row(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "schedules.db"))

    await adeclare_schedules(db, [digest()], "os-1")
    await adeclare_schedules(db, [digest(cron="30 8 * * *")], "os-1")

    (schedule,) = ScheduleManager(db).list_all()
    assert schedule.cron_expr == "30 8 * * *"


async def test_a_schedule_code_no_longer_declares_is_turned_off_and_comes_back(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "schedules.db"))
    manager = ScheduleManager(db)
    await adeclare_schedules(db, [digest()], "os-1")
    other = manager.create(name="someone-elses", cron="0 1 * * *", endpoint="/agents/digest/runs")

    await adeclare_schedules(db, [], "os-1")

    stored = {schedule.name: schedule for schedule in manager.list_all()}
    assert not stored["daily-digest"].enabled and stored["daily-digest"].disabled_reason == NOT_DECLARED_REASON
    # A schedule that no trigger declared is left alone.
    assert stored[other.name].enabled

    await adeclare_schedules(db, [digest()], "os-1")

    assert manager.get(stored["daily-digest"].id).enabled


async def test_a_schedule_trigger_turns_the_scheduler_on(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "schedules.db"))
    agent = Agent(id="digest", telemetry=False)

    agent_os = AgentOS(agents=[agent], db=db, triggers=[digest()], telemetry=False)

    assert agent_os._scheduler_enabled is True
