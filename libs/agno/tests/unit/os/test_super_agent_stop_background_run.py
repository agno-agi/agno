"""Super Agent stops a background run its conversation started, and reports it as stopped, not failed."""

import json

import pytest

from agno.os.manager import background_runs
from agno.os.manager.finished_work import FinishedWorkReports
from agno.os.manager.linked_work import LINKED_WORK_KEY
from agno.os.manager.prompts import BACKGROUND_RUNS_NOT_SHOWN_INSTRUCTIONS as NOT_SHOWN
from agno.os.manager.prompts import BACKGROUND_RUNS_SHOWN_INSTRUCTIONS as SHOWN
from agno.run.authorization import authorization_scope
from agno.run.cancel import is_cancelled
from tests.unit.os.test_super_agent_background_runs import (
    CHANGED,
    finish,
    gates,  # noqa: F401
    plain,  # noqa: F401
    scenario,
    scripted_models_are_sent_the_block,  # noqa: F401
    system,  # noqa: F401
)

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")


@pytest.fixture(autouse=True)
def short_wait(monkeypatch):
    # A gated run does not end until its gate opens, so the stop is not waited for.
    monkeypatch.setattr(background_runs, "_STOP_WAIT_SECONDS", 0.3)
    monkeypatch.setattr(background_runs, "_STOP_POLL_SECONDS", 0.05)


async def stop(system, run_context, run_id):  # noqa: F811
    with authorization_scope(lambda: run_context.authorization):
        return json.loads(await system.tools.astop_background_run(run_id, _agno_run_context=run_context))


def entry(run_context, run_id):
    return next(item for item in run_context.session_state[LINKED_WORK_KEY] if item["id"] == run_id)


def test_super_agent_has_a_tool_that_stops_a_background_run(plain):  # noqa: F811
    assert "stop_background_run" in plain.tools.functions and "stop_background_run" in plain.tools.async_functions
    assert not plain.tools.async_functions["stop_background_run"].requires_confirmation
    for said in (SHOWN, NOT_SHOWN):
        told = " ".join(said.split())
        assert (
            "If someone asks you to stop a background run, call stop_background_run and report the status and note it returns."
            in told
        )
        assert (
            "If the run stopped at their request, say so. If it had already ended or was paused, tell them which."
            in told
        )
        assert "say it was stopped" not in told
    assert json.loads(plain.tools.stop_background_run("run"))["error"].startswith("Stopping a background run needs")


def test_a_background_run_is_stopped_on_request(system):  # noqa: F811
    async def steps():
        run_context = system.context()
        receipt = await system.start(run_context)
        run_id = receipt["run_id"]
        stopped = await stop(system, run_context, run_id)
        assert stopped["stopped"] is True and stopped["run_id"] == run_id and stopped["agent_id"] == "writer"
        assert is_cancelled(run_id)
        await finish(system, run_id=run_id)
        assert system.row(run_id)["status"] == "CANCELLED"
        checked = await system.check(run_context, run_id)
        assert (checked["status"], checked["meaning"]) == ("CANCELLED", "stopped on the person's request")
        if stopped["status"] == "CANCELLED":
            # A queued run ends at once.
            assert stopped["note"] == "Stopped on the person's request."
        else:
            assert stopped["note"].startswith("Told to stop. It ends at its next step")
        # The conversation that stopped it is given no finished-work report of its end.
        assert entry(run_context, run_id)["stopped"] is True
        session = {"session_data": {"session_state": run_context.session_state}}
        work = {"kind": "run", "id": run_id, "status": "CANCELLED"}
        assert FinishedWorkReports._listed(session, work) is None
        # The next turn is told it was stopped on request, not that it failed.
        block = await system.block(system.context(run_id="next-run", session="chat"))
        return stopped, block

    scenario(steps)


def test_the_work_list_says_a_run_was_stopped_on_request(system):  # noqa: F811
    async def steps():
        run_context = system.context()
        receipt = await system.start(run_context)
        await stop(system, run_context, receipt["run_id"])
        await finish(system, run_id=receipt["run_id"])
        later = system.context(run_id="next-run")
        later.session_state = run_context.session_state
        return await system.block(later)

    block = scenario(steps)
    if system.queue is None:
        # The run was still going when the stop returned, so its end is news to the next turn.
        assert "stopped on the person's request" in block and CHANGED in block
    else:
        # A queued run ended in the stop itself, which told the model: nothing is left to list.
        assert block == ""
    assert "failed" not in block and "cancelled" not in block


def test_a_run_that_already_ended_is_left_as_it_is(system):  # noqa: F811
    async def steps():
        run_context = system.context()
        receipt = await system.start(run_context)
        await finish(system, run_id=receipt["run_id"])
        return await stop(system, run_context, receipt["run_id"]), receipt["run_id"]

    stopped, run_id = scenario(steps)
    assert stopped["stopped"] is False and stopped["status"] == "COMPLETED"
    assert stopped["note"] == "It had already ended: finished."
    assert not is_cancelled(run_id)


def test_only_a_run_of_this_conversation_is_stopped_and_only_by_a_person_who_may_run_it(plain):  # noqa: F811
    async def steps():
        mine = plain.context()
        receipt = await plain.start(mine)
        run_id = receipt["run_id"]
        other = await stop(plain, plain.context(session="another-chat"), run_id)
        assert other["error"].startswith(f"Run {run_id} was not started from this conversation.")
        # Session state can be sent by a client: another person's entry for the run stops nothing.
        forged = plain.context(user="bob")
        forged.session_state = mine.session_state
        assert "not a run you started" in (await stop(plain, forged, run_id))["error"]
        without = plain.context(scopes=[])
        without.session_state = mine.session_state
        assert (await stop(plain, without, run_id))["error"].startswith("Not stopped: ")
        assert not is_cancelled(run_id)
        await finish(plain, run_id=run_id)
        assert plain.row(run_id)["status"] == "COMPLETED"

    scenario(steps)


def test_a_paused_run_that_stays_paused_is_not_called_stopped(plain, monkeypatch):  # noqa: F811
    async def steps():
        run_context = plain.context()
        receipt = await plain.start(run_context)
        run_id = receipt["run_id"]
        # Without the durable queue a run paused for a person stays paused when it is told to stop.
        monkeypatch.setattr(background_runs, "run_state", lambda entry, row: "PAUSED")
        stopped = await stop(plain, run_context, run_id)
        assert (stopped["stopped"], stopped["status"]) == (False, "PAUSED")
        assert stopped["note"].startswith("Not stopped: it is paused for a person and stays paused.")
        # Its end, when it comes, is reported to this conversation like any other.
        assert "stopped" not in entry(run_context, run_id)
        monkeypatch.undo()
        await finish(plain, run_id=run_id)

    scenario(steps)
