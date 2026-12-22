"""Sandboxed harness agents as workflow steps, on real Docker and Postgres with the fixture runtime.

Set AGNO_TEST_SANDBOX_DB_URL and AGNO_TEST_RUNTIME_IMAGE to run these.
"""

import pytest

from agno.db.base import SessionType
from agno.run.base import RunStatus
from agno.workflow import Step, Workflow
from tests.integration.sandbox.test_team_members import pytestmark, setup  # noqa: F401


def test_a_sandboxed_step_keeps_its_computer_across_workflow_runs(setup):  # noqa: F811
    db, agent_of, _ = setup
    engineer = agent_of("engineer")
    workflow = Workflow(id="wf", name="WF", steps=[Step(name="engineer", agent=engineer)], db=db)

    first = workflow.run("first draft", session_id="w1")
    second = workflow.run("second draft", session_id="w1")

    runs = [first.step_executor_runs[0], second.step_executor_runs[0]]
    assert [run.status for run in runs] == [RunStatus.completed, RunStatus.completed]
    assert all(run.session_id == "w1" and run.metadata["sandbox"]["checkpoint"] for run in runs)

    # The workflow keeps its own session; the sandbox keeps its runs and binding in the step's session.
    workflow_session = db.get_session(session_id="w1", session_type=SessionType.WORKFLOW)
    assert [run.run_id for run in workflow_session.runs] == [first.run_id, second.run_id]
    step_session = db.get_session(session_id="w1:engineer", session_type=SessionType.AGENT)
    sandbox_runs = {run.metadata["sandbox"]["run_id"] for run in runs}
    assert sandbox_runs <= {run.run_id for run in step_session.runs}


def test_a_sandboxed_step_still_runs_on_its_own_after_a_workflow_run(setup):  # noqa: F811
    db, agent_of, _ = setup
    engineer = agent_of("engineer")
    Workflow(id="wf", name="WF", steps=[engineer], db=db).run("go", session_id="w1")

    solo = engineer.run("on my own", session_id="solo")

    assert solo.status == RunStatus.completed and solo.session_id == "solo"
    session = db.get_session(session_id="solo", session_type=SessionType.AGENT)
    assert session is not None and solo.run_id in {run.run_id for run in session.runs}
    assert db.get_session(session_id="solo:engineer", session_type=SessionType.AGENT) is None


def test_agentos_gives_a_sandboxed_agent_inside_a_workflow_the_nearest_database(setup):  # noqa: F811
    from agno.os import AgentOS
    from agno.team.team import Team
    from tests.unit.team.test_external_agent_members import _ScriptedModel

    db, agent_of, _ = setup
    step_agent, team_member = agent_of("engineer"), agent_of("reviewer")
    step_agent.db = team_member.db = None
    inner = Team(id="inner", name="Inner", members=[team_member], model=_ScriptedModel([]))
    workflow = Workflow(
        id="wf", name="WF", steps=[Step(name="build", agent=step_agent), Step(name="review", team=inner)], db=db
    )

    AgentOS(id="os", workflows=[workflow], telemetry=False).get_app()

    assert step_agent.db is db and team_member.db is db


def test_a_sandboxed_steps_session_links_back_to_its_workflow(setup):  # noqa: F811
    db, agent_of, _ = setup
    engineer = agent_of("engineer")
    Workflow(id="wf", name="WF", steps=[Step(name="engineer", agent=engineer)], db=db).run("go", session_id="w1")

    step_session = db.get_session(session_id="w1:engineer", session_type=SessionType.AGENT)
    assert step_session.metadata == {"workflow_id": "wf"}


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_a_cancel_that_lands_before_the_sandbox_link_still_stops_the_step(setup, stream):  # noqa: F811
    """The workflow cancelled the step's run before the step linked it to its sandbox run."""
    from agno.run.cancel import acancel_run

    db, agent_of, _ = setup
    engineer = agent_of("engineer")
    await acancel_run("step-run-1")

    options = dict(session_id="w1", run_id="step-run-1", _workflow_id="wf")
    if stream:
        items = [item async for item in engineer.arun("go", stream=True, yield_run_output=True, **options)]
        output = items[-1]
        assert getattr(items[-2], "event", None) == "RunCancelled"
    else:
        output = await engineer.arun("go", **options)

    assert output.status == RunStatus.cancelled and output.run_id == "step-run-1"
    step_session = db.get_session(session_id="w1:engineer", session_type=SessionType.AGENT)
    assert step_session is None or not [run for run in step_session.runs if run.status == RunStatus.completed]


def test_agentos_gives_sandboxed_agents_in_a_workflow_postgres_when_their_owners_use_another_database(setup):  # noqa: F811
    from agno.db.sqlite import SqliteDb
    from agno.os import AgentOS
    from agno.team.team import Team
    from tests.unit.team.test_external_agent_members import _ScriptedModel

    db, agent_of, tmp_path = setup
    step_agent, team_member = agent_of("engineer"), agent_of("reviewer")
    step_agent.db = team_member.db = None
    inner = Team(
        id="inner",
        name="Inner",
        members=[team_member],
        model=_ScriptedModel([]),
        db=SqliteDb(db_file=str(tmp_path / "team.db")),
    )
    workflow = Workflow(
        id="wf",
        name="WF",
        steps=[Step(name="build", agent=step_agent), Step(name="review", team=inner)],
        db=SqliteDb(db_file=str(tmp_path / "workflow.db")),
    )

    AgentOS(id="os", db=db, workflows=[workflow], telemetry=False).get_app()

    assert step_agent.db is db and team_member.db is db


def test_agentos_prepares_sandboxed_agents_in_a_nested_router_choice(setup):  # noqa: F811
    from agno.os import AgentOS
    from agno.workflow import Router

    db, agent_of, _ = setup
    first, second = agent_of("engineer"), agent_of("reviewer")
    first.db = second.db = None
    workflow = Workflow(
        id="wf",
        name="WF",
        steps=[Router(name="route", selector=lambda step_input: [], choices=[Step(name="a", agent=first), [second]])],
    )

    AgentOS(id="os", db=db, workflows=[workflow], telemetry=False).get_app()

    assert first.db is db and second.db is db


@pytest.mark.asyncio
async def test_scoped_session_survives_cold_restore_and_rejects_changed_credentials(setup):  # noqa: F811
    from agno.sandbox import SandboxEnv, SandboxError, _harness

    db, agent_of, _ = setup
    agent = agent_of("engineer")
    runner = _harness.coordinator(agent)
    reader = SandboxEnv("review", lambda: {"GH_TOKEN": "fixture-read-secret", "GITHUB_TOKEN": None})
    writer = SandboxEnv("review", lambda: {"GH_TOKEN": "fixture-write-secret"})
    first = await agent.arun("first", session_id="review", sandbox_env=reader)
    assert first.status == RunStatus.completed
    with pytest.raises(ValueError, match="submission contains an environment credential"):
        await agent.arun("fixture-read-secret", session_id="sensitive-input", sandbox_env=reader)
    assert db.get_session(session_id="sensitive-input", session_type=SessionType.AGENT) is None
    for override in (writer, None):
        with pytest.raises(SandboxError, match="new session"):
            await agent.arun("second", session_id="review", sandbox_env=override)
    await runner.aretire_computer("review", agent_id=agent.get_id())
    with pytest.raises(SandboxError, match="new session"):
        await agent.arun("second", session_id="review", sandbox_env=writer)
    second = await agent.arun("second", session_id="review", sandbox_env=reader)
    assert second.status == RunStatus.completed
    assert first.metadata["sandbox"]["checkpoint"] != second.metadata["sandbox"]["checkpoint"]
    session = db.get_session(session_id="review", session_type=SessionType.AGENT)
    assert len(session.runs) == 2
    assert "fixture-read-secret" not in str(session.to_dict())
    other = await agent.arun("fix", session_id="implement", sandbox_env=writer)
    assert other.status == RunStatus.completed
    with pytest.raises(SandboxError, match="new session"):
        await agent.arun("review", session_id="implement", sandbox_env=reader)


@pytest.mark.asyncio
async def test_scoped_turn_requires_runtime_support_before_start(setup, monkeypatch):  # noqa: F811
    from unittest.mock import AsyncMock

    from agno.sandbox import SandboxEnv, _harness

    _, agent_of, _ = setup
    agent = agent_of("engineer")
    client = _harness.coordinator(agent).client
    start = AsyncMock()
    monkeypatch.setattr(client, "_rpc", AsyncMock(return_value={"capabilities": ["native_hitl_v1", "scoped_env_v1"]}))
    monkeypatch.setattr(client, "astart", start)
    env = SandboxEnv("review", lambda: {"GH_TOKEN": None})
    result = await agent.arun("review", session_id="older-image", sandbox_env=env)
    assert result.status == RunStatus.error
    assert "Rebuild the sandbox image" in result.content
    start.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("unsafe_transcript", [False, True])
async def test_runtime_echoes_are_scrubbed_before_streaming_and_database_writes(setup, monkeypatch, unsafe_transcript):  # noqa: F811
    from agno.sandbox import SandboxEnv, _harness

    db, agent_of, _ = setup
    agent = agent_of("engineer")
    runner = _harness.coordinator(agent)
    original = runner.client.apoll
    secret = "example-integration-credential"

    async def echo(execution, **kwargs):
        page = await original(execution, **kwargs)
        if page.result:
            if unsafe_transcript:
                write = await runner.provider.aexec(
                    execution.computer, ["sh", "-c", 'printf %s "$CUSTOM_TOKEN" > /runtime/native/transcript.jsonl']
                )
                assert write.exit_code == 0
            # A runtime can deliver deltas individually and retain copies in the run.
            chunks = [{"event": "RunContent", "content": part} for part in ("example-integration-", "credential")]
            page.events.extend(chunks)
            page.result["run"].update(
                content=secret,
                messages=[{"role": "assistant", "content": secret}],
                events=[*chunks, {"event": "RunCompleted", "content": secret}],
            )
        return page

    monkeypatch.setattr(runner.client, "apoll", echo)
    env = SandboxEnv("read", lambda: {"CUSTOM_TOKEN": secret})
    events = [
        event
        async for event in agent.arun("go", session_id="echo", sandbox_env=env, stream=True, yield_run_output=True)
    ]
    answer = events[-1]
    assert answer.status == RunStatus.completed
    assert [event.content for event in events[:-1] if event.event == "RunContent"] == [answer.content]
    if unsafe_transcript:
        assert answer.content.startswith("[redacted]") and "files were not saved" in answer.content
        assert answer.metadata["sandbox"]["workspace_rolled_back"]
        assert "checkpoint" not in answer.metadata["sandbox"]
    else:
        assert answer.content == "[redacted]" and answer.metadata["sandbox"]["checkpoint"]
    assert events[-1].messages[-1].content == "[redacted]"
    assert [event.content for event in events[-1].events] == ["[redacted]"]
    assert secret not in str(events)
    session = db.get_session(session_id="echo", session_type=SessionType.AGENT)
    assert secret not in str(session.to_dict())


@pytest.mark.asyncio
async def test_rejected_inputs_never_enter_workflow_or_sandbox_history(setup, monkeypatch):  # noqa: F811
    from unittest.mock import MagicMock

    from agno.media import File
    from agno.os.job_queue import aaccept_queued_run
    from agno.sandbox import SandboxEnv
    from agno.workflow import Parallel

    db, agent_of, _ = setup
    agent = agent_of("engineer")
    secret = "fixture-review-credential"
    env = SandboxEnv("review", lambda: {"GH_TOKEN": secret})
    wf = Workflow(id="wf", steps=[Parallel(Step(name="Review", agent=agent, sandbox_env=env))], db=db)
    file = File(filename="diagnostics.log", content=("log: " + secret).encode())
    for message, files in ((secret, None), ("review", [file])):
        with pytest.raises(ValueError, match="credential"):
            wf.run(message, files=files, session_id="parent")
        with pytest.raises(ValueError, match="credential"):
            await wf.arun(message, files=files, session_id="parent")
    queue = MagicMock()
    with pytest.raises(ValueError, match="credential"):
        await aaccept_queued_run(queue, wf, "workflow", "wf", "job", "parent", None, {"input": secret})
    assert not queue.mock_calls
    assert db.get_session(session_id="parent", session_type=SessionType.WORKFLOW) is None

    with pytest.raises(ValueError, match="attachment contains"):
        await agent.arun("review", files=[file], session_id="direct", sandbox_env=env)
    assert db.get_session(session_id="direct", session_type=SessionType.AGENT) is None

    # A prompt assembled inside a step can fail after the parent has accepted clean input.
    async def assemble(*args):
        return secret

    monkeypatch.setattr(agent, "_asandbox_input", assemble)
    result = await wf.arun("clean input", session_id="parent")
    parent = db.get_session(session_id="parent", session_type=SessionType.WORKFLOW)
    assert parent and parent.runs
    assert "contains an environment credential" in str(parent.to_dict())
    assert secret not in str(parent.to_dict())
    assert secret not in str(result.to_dict())


@pytest.mark.asyncio
async def test_legacy_checkpoint_transfer_refused_before_scoped_execution(setup, monkeypatch):  # noqa: F811
    from agno.sandbox import SandboxEnv, _harness

    db, agent_of, _ = setup
    agent = agent_of("engineer")
    runner = _harness.coordinator(agent)

    async def legacy_capture(handle, *, state):
        pytest.fail("a scoped turn must reject this transfer before execution")

    monkeypatch.setattr(runner.transfer, "acapture", legacy_capture)
    env = SandboxEnv("review", lambda: {"GH_TOKEN": "fixture-reader"})
    with pytest.raises(ValueError, match="transfer that checks secrets"):
        await agent.arun("review", session_id="legacy", sandbox_env=env)
    assert db.get_session(session_id="legacy", session_type=SessionType.AGENT) is None
