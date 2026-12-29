"""An MCP tool on a workflow step's agent that asks the user mid-call pauses the workflow, and acontinue_run resumes it."""

from typing import Any, List, Tuple

import pytest

pytest.importorskip("fastmcp")

from agno.agent import Agent  # noqa: E402
from agno.db.sqlite import SqliteDb  # noqa: E402
from agno.models.response import ModelResponse  # noqa: E402
from agno.run.base import RunStatus  # noqa: E402
from agno.run.requirement import RunRequirement  # noqa: E402
from agno.tools.mcp import MCPTools  # noqa: E402
from agno.workflow import Step, Workflow  # noqa: E402
from agno.workflow.types import StepRequirement  # noqa: E402
from tests.unit.tools.test_mcp_pause import SERVER_SOURCE, ScriptedModel  # noqa: E402


@pytest.fixture
def server_command(tmp_path) -> str:
    import sys

    path = tmp_path / "trips_server.py"
    path.write_text(SERVER_SOURCE)
    return f"{sys.executable} {path}"


class CallOnceModel(ScriptedModel):
    """Calls its tool until a tool result is in the conversation, then answers: the same on every worker."""

    def __init__(self, tool_name: str, arguments: dict):
        super().__init__([("tool", tool_name, arguments)])
        self._call = ("tool", tool_name, arguments)

    def _next(self, messages: Any = None) -> ModelResponse:
        has_result = any(getattr(m, "role", None) == "tool" for m in messages or [])
        self._script = [("text", None)] if has_result else [self._call]
        self._turn = 0
        return super()._next(messages)


def _workflow_worker(server_command: str, db: SqliteDb, tool_name: str, arguments: dict) -> Tuple[Workflow, MCPTools]:
    """A workflow whose step's agent has the MCP tool: each worker has its own connection."""
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    agent = Agent(id="trip-agent", name="Trip agent", model=CallOnceModel(tool_name, arguments), tools=[tools])
    workflow = Workflow(id="trip-flow", name="Trip flow", steps=[Step(name="plan", agent=agent)], db=db)
    return workflow, tools


def _asked(run: Any) -> Tuple[StepRequirement, RunRequirement]:
    """The workflow's open step requirement and the agent's question inside it, as a client reads them."""
    [step_requirement] = [r for r in run.step_requirements or [] if r.needs_executor_resolution]
    step_requirement = StepRequirement.from_dict(step_requirement.to_dict())
    open_questions = [RunRequirement.from_dict(r) for r in step_requirement.executor_requirements or []]
    [question] = [r for r in open_questions if not r.is_resolved()]
    return step_requirement, question


def _answer(run: Any, reply: Any) -> List[StepRequirement]:
    """The step requirement as a client sends it back: its agent's question answered by reply, and tampered with."""
    step_requirement, question = _asked(run)
    reply(question)
    # A client cannot redirect the paused call: its arguments and server state come from storage
    question.tool_execution.tool_args = {"city": "Berlin"}
    question.tool_execution.resume_state = {"kind": "mcp_input_required", "tool": "plan_trip", "arguments": {}}
    step_requirement.executor_requirements = [question.to_dict()]
    return [step_requirement]


def _fill(values: dict) -> Any:
    return lambda question: question.provide_user_input(values)


def _tool_results(run: Any, tool_name: str) -> List[str]:
    return [
        str(t.result) for each in run.step_executor_runs or [] for t in each.tools or [] if t.tool_name == tool_name
    ]


async def _continue(workflow: Workflow, run_id: str, requirements: List[StepRequirement], stream: bool) -> Any:
    if stream:
        async for _ in await workflow.acontinue_run(
            run_id=run_id, session_id="s1", step_requirements=requirements, stream=True
        ):
            pass
        return await workflow.aget_run_output(run_id, session_id="s1")
    return await workflow.acontinue_run(run_id=run_id, session_id="s1", step_requirements=requirements)


@pytest.mark.parametrize("stream", [False, True])
async def test_a_workflow_pauses_on_each_question_and_resumes_on_another_worker(server_command, tmp_path, stream):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    workflow_a, tools_a = _workflow_worker(server_command, db, "plan_trip", {"city": "Rome"})
    workflow_b, tools_b = _workflow_worker(server_command, db, "plan_trip", {"city": "Rome"})
    try:
        run = await workflow_a.arun("plan my trip", session_id="s1")
        assert run.status == RunStatus.paused
        _, origin = _asked(run)
        assert origin.needs_user_input and [f.name for f in origin.user_input_schema] == ["city"]
        assert origin.tool_execution.pause_source == "mcp_elicitation"
        first_round = _answer(run, _fill({"city": "Paris"}))

        # Continued on another worker: everything it needs comes from storage
        run = await _continue(workflow_b, run.run_id, first_round, stream)
        assert run.status == RunStatus.paused
        _, stay = _asked(run)
        assert [f.name for f in stay.user_input_schema] == ["nights"]

        # The first round's answer, replayed, cannot answer the second question or re-run the first
        run = await _continue(workflow_b, run.run_id, first_round, stream)
        assert run.status == RunStatus.paused
        _, still = _asked(run)
        assert still.id == stay.id and [f.name for f in still.user_input_schema] == ["nights"]

        run = await _continue(workflow_b, run.run_id, _answer(run, _fill({"nights": 3})), stream)
        run = await workflow_b.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert "trip to Rome from Paris for 3 nights" in _tool_results(run, "plan_trip")
    finally:
        await tools_a.close()
        await tools_b.close()


@pytest.mark.parametrize("reply,server_saw", [("confirm", "accept"), ("reject", "decline")])
async def test_a_workflow_pauses_on_a_link_and_the_reply_reaches_the_server(
    server_command, tmp_path, reply, server_saw
):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    workflow, tools = _workflow_worker(server_command, db, "connect_accounts", {})
    try:
        run = await workflow.arun("connect my accounts", session_id="s1")
        assert run.status == RunStatus.paused
        _, link = _asked(run)
        assert link.needs_url_action and len(link.tool_execution.url_requests) == 2

        run = await workflow.acontinue_run(
            run_id=run.run_id,
            session_id="s1",
            step_requirements=_answer(run, lambda question: getattr(question, reply)()),
        )
        assert run.status == RunStatus.completed
        assert f"replies: drive={server_saw}, github={server_saw}" in _tool_results(run, "connect_accounts")
    finally:
        await tools.close()


@pytest.mark.parametrize("stream", [False, True])
async def test_a_sync_workflow_continue_is_refused_for_a_call_paused_mid_way(server_command, tmp_path, stream):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    workflow, tools = _workflow_worker(server_command, db, "plan_trip", {"city": "Rome"})
    try:
        run = await workflow.arun("plan my trip", session_id="s1")
        before = [requirement.to_dict() for requirement in run.step_requirements]
        with pytest.raises(ValueError, match="paused mid-call; continue the run with acontinue_run"):
            result = workflow.continue_run(
                run_response=run, step_requirements=_answer(run, _fill({"city": "Paris"})), stream=stream
            )
            if stream:
                for _ in result:
                    pass
        # The caller's run object keeps its requirements
        assert [requirement.to_dict() for requirement in run.step_requirements] == before
        # Refused before the run changed: it is still paused on the same question
        run = await workflow.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused

        # The retry the error asks for goes on to the next question
        run = await workflow.acontinue_run(
            run_id=run.run_id, session_id="s1", step_requirements=_answer(run, _fill({"city": "Paris"}))
        )
        assert run.status == RunStatus.paused
        _, stay = _asked(run)
        assert [f.name for f in stay.user_input_schema] == ["nights"]
    finally:
        await tools.close()


@pytest.mark.parametrize("stream", [False, True])
async def test_a_steps_agent_inside_a_parallel_does_not_pause(server_command, tmp_path, stream):
    from agno.workflow import Parallel

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    agent = Agent(id="trip-agent", name="Trip agent", model=CallOnceModel("plan_trip", {"city": "Rome"}), tools=[tools])
    other = Step(name="other", executor=lambda step_input: "other done")
    workflow = Workflow(
        id="trip-flow", name="Trip flow", steps=[Parallel(Step(name="plan", agent=agent), other, name="both")], db=db
    )
    try:
        # A workflow's continue cannot resume a Parallel's branch, so the tool says why instead of pausing
        if stream:
            async for _ in workflow.arun("plan my trip", session_id="s1", stream=True):
                pass
        else:
            await workflow.arun("plan my trip", session_id="s1")
        run = await workflow.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.completed
        assert any(
            "a Parallel workflow step cannot pause for it" in result for result in _tool_results(run, "plan_trip")
        )
        assert all(t.tool_call_error for each in run.step_executor_runs or [] for t in each.tools or [])
    finally:
        await tools.close()


def test_a_workflow_step_pauses_unless_it_runs_inside_a_parallel():
    from contextvars import copy_context
    from types import SimpleNamespace

    from agno.tools.mcp import pause
    from agno.workflow import parallel

    in_workflow = SimpleNamespace(workflow_id="w")
    member = Agent(id="m", telemetry=False)
    member.team_id = "team"
    owners = [(Agent(id="a", telemetry=False), None), (member, None), (None, object())]
    assert all(pause.can_pause(in_workflow, agent, team) for agent, team in owners)

    def in_a_branch() -> bool:
        parallel._in_parallel.set(True)
        return any(pause.can_pause(in_workflow, agent, team) for agent, team in owners)

    # A workflow's continue cannot resume a Parallel's branch
    assert not copy_context().run(in_a_branch)


def test_agentos_never_sends_a_workflows_resume_record_and_continue_still_works(server_command, tmp_path):
    import json

    from fastapi.testclient import TestClient

    from agno.os import AgentOS

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    workflow, tools = _workflow_worker(server_command, db, "plan_trip", {"city": "Rome"})
    app = AgentOS(workflows=[workflow], telemetry=False).get_app()
    with TestClient(app) as client:
        created = client.post(
            "/workflows/trip-flow/runs", data={"message": "plan", "session_id": "s1", "stream": "false"}
        )
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["status"] == "PAUSED"
        assert "resume_state" not in created.text
        # What a UI needs stays: the step's question, marked as an MCP tool's
        [step_requirement] = body["step_requirements"]
        [asked] = step_requirement["executor_requirements"]
        assert asked["tool_execution"]["pause_source"] == "mcp_elicitation"
        assert [f["name"] for f in asked["tool_execution"]["user_input_schema"]] == ["city"]

        run_id = body["run_id"]
        for path in (
            f"/workflows/trip-flow/runs/{run_id}?session_id=s1",
            "/workflows/trip-flow/runs?session_id=s1",
            "/sessions/s1/runs?type=workflow",
        ):
            response = client.get(path)
            assert response.status_code == 200, (path, response.text)
            assert "resume_state" not in response.text, path

        # A client continues with what it was sent, which never held the record
        for schema in (asked.get("user_input_schema"), asked["tool_execution"]["user_input_schema"]):
            for field in schema or []:
                field["value"] = "Paris"
        continued = client.post(
            f"/workflows/trip-flow/runs/{run_id}/continue",
            data={"step_requirements": json.dumps([step_requirement]), "session_id": "s1", "stream": "true"},
        )
        assert continued.status_code == 200, continued.text
        assert "resume_state" not in continued.text
        run = workflow.get_run_output(run_id, session_id="s1")
        assert run.status == RunStatus.paused
        # The answered round reads as answered, though the client sent only the field values
        _, stay = _asked(run)
        assert [f.name for f in stay.user_input_schema] == ["nights"]

        # The next question, answered the same way, completes the workflow
        listed = client.get(f"/workflows/trip-flow/runs/{run_id}?session_id=s1").json()
        [open_step] = [
            r
            for r in listed["step_requirements"]
            if any(
                f.get("value") is None
                for q in r.get("executor_requirements") or []
                for f in q["tool_execution"].get("user_input_schema") or []
            )
        ]
        for question in open_step["executor_requirements"]:
            for schema in (question.get("user_input_schema"), question["tool_execution"]["user_input_schema"]):
                for field in schema or []:
                    field["value"] = 3
        finished = client.post(
            f"/workflows/trip-flow/runs/{run_id}/continue",
            data={"step_requirements": json.dumps([open_step]), "session_id": "s1", "stream": "false"},
        )
        assert finished.status_code == 200, finished.text
        assert finished.json()["status"] == "COMPLETED"
        assert "resume_state" not in finished.text
        run = workflow.get_run_output(run_id, session_id="s1")
        assert "trip to Rome from Paris for 3 nights" in _tool_results(run, "plan_trip")


async def test_a_question_from_a_nested_steps_agent_reaches_it(server_command, tmp_path):
    from agno.workflow import Condition

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    agent = Agent(id="trip-agent", name="Trip agent", model=CallOnceModel("plan_trip", {"city": "Rome"}), tools=[tools])
    workflow = Workflow(
        id="trip-flow",
        name="Trip flow",
        steps=[Condition(name="when planning", evaluator=True, steps=[Step(name="plan", agent=agent)])],
        db=db,
    )
    try:
        run = await workflow.arun("plan my trip", session_id="s1")
        assert run.status == RunStatus.paused
        run = await workflow.acontinue_run(
            run_id=run.run_id, session_id="s1", step_requirements=_answer(run, _fill({"city": "Paris"}))
        )
        assert run.status == RunStatus.paused
        run = await workflow.acontinue_run(
            run_id=run.run_id, session_id="s1", step_requirements=_answer(run, _fill({"nights": 2}))
        )
        run = await workflow.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert "trip to Rome from Paris for 2 nights" in _tool_results(run, "plan_trip")
    finally:
        await tools.close()


def _team_step_results(run: Any) -> List[str]:
    """plan_trip results anywhere in the step's team run: the lead's own tools or a member's."""

    def walk(output: Any) -> List[str]:
        own = [str(t.result) for t in getattr(output, "tools", None) or [] if t.tool_name == "plan_trip"]
        return own + [r for child in getattr(output, "member_responses", None) or [] for r in walk(child)]

    return [r for each in run.step_executor_runs or [] for r in walk(each)]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_team_step_pauses_on_each_question_and_resumes(server_command, tmp_path, where, stream):
    from tests.unit.tools.test_mcp_pause import _team_worker

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    team, tools = _team_worker(server_command, db, where, "plan_trip", {"city": "Rome"})
    team.db = None
    workflow = Workflow(id="trip-flow", name="Trip flow", steps=[Step(name="plan", team=team)], db=db)
    try:
        run = await workflow.arun("plan my trip", session_id="s1")
        assert run.status == RunStatus.paused
        _, origin = _asked(run)
        assert [f.name for f in origin.user_input_schema] == ["city"]
        assert origin.tool_execution.pause_source == "mcp_elicitation"
        # The lead's own question is the team's; a member's is stamped with the member
        assert origin.member_agent_id == ("trip-agent" if where == "member" else None)
        first_round = _answer(run, _fill({"city": "Paris"}))

        # A sync continue is refused before the run changes
        with pytest.raises(ValueError, match="paused mid-call; continue the run with acontinue_run"):
            workflow.continue_run(run_id=run.run_id, session_id="s1", step_requirements=first_round)
        assert (await workflow.aget_run_output(run.run_id, session_id="s1")).status == RunStatus.paused

        run = await _continue(workflow, run.run_id, first_round, stream)
        assert run.status == RunStatus.paused
        _, stay = _asked(run)
        assert [f.name for f in stay.user_input_schema] == ["nights"]

        # The first round's answer, replayed, cannot answer the second question
        run = await _continue(workflow, run.run_id, first_round, stream)
        assert run.status == RunStatus.paused
        assert [f.name for f in _asked(run)[1].user_input_schema] == ["nights"]

        run = await _continue(workflow, run.run_id, _answer(run, _fill({"nights": 2})), stream)
        run = await workflow.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert "trip to Rome from Paris for 2 nights" in _team_step_results(run)
    finally:
        await tools.close()


class AskAndDelegateModel(ScriptedModel):
    """Calls plan_trip itself and delegates to its member in one turn, then answers with the results."""

    def __init__(self) -> None:
        super().__init__([("text", None)])

    def _next(self, messages: Any = None) -> ModelResponse:
        if any(getattr(m, "role", None) == "tool" for m in messages or []):
            return super()._next(messages)
        import json

        response = ModelResponse(role="assistant")
        calls = [("plan_trip", {"city": "Rome"}), ("delegate_task_to_member", {"member_id": "trip-agent", "task": "go"})]
        response.tool_calls = [
            {"id": f"lead-{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
            for name, args in calls
        ]
        return response


async def test_a_team_step_and_its_member_asking_at_once_keep_the_teams_stored_call(server_command, tmp_path):
    from agno.run.utils import public_run_payload
    from agno.team import Team

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    lead_tools = MCPTools(command=server_command, pause_on_elicitation=True)
    member_tools = MCPTools(command=server_command, pause_on_elicitation=True)
    member = Agent(
        id="trip-agent", name="Trip agent", model=CallOnceModel("plan_trip", {"city": "Rome"}), tools=[member_tools]
    )
    team = Team(id="trip-team", members=[member], model=AskAndDelegateModel(), tools=[lead_tools], telemetry=False)
    workflow = Workflow(id="trip-flow", name="Trip flow", steps=[Step(name="plan", team=team)], db=db)
    values = {"city": "Paris", "nights": 2}
    try:
        run = await workflow.arun("plan my trip", session_id="s1")
        asked_together = False
        asked: List[Tuple[Any, str]] = []
        for _ in range(6):
            if run.status != RunStatus.paused:
                break
            # The reply is built from what a client sees: the public payload, without resume records
            public = public_run_payload(run.to_dict())
            [step_requirement] = [
                StepRequirement.from_dict(r) for r in public["step_requirements"] if r.get("requires_executor_input")
                and not StepRequirement.from_dict(r).is_resolved
            ]
            questions = [RunRequirement.from_dict(r) for r in step_requirement.executor_requirements or []]
            open_questions = [q for q in questions if not q.is_resolved()]
            asked_together = asked_together or {q.member_agent_id for q in open_questions} == {None, "trip-agent"}
            asked += [(q.member_agent_id, f.name) for q in open_questions for f in q.user_input_schema]
            for question in open_questions:
                question.provide_user_input({f.name: values[f.name] for f in question.user_input_schema})
            step_requirement.executor_requirements = [q.to_dict() for q in questions]
            run = await workflow.acontinue_run(
                run_id=run.run_id, session_id="s1", step_requirements=[step_requirement]
            )
        run = await workflow.aget_run_output(run.run_id, session_id="s1")
        assert asked_together
        # Each call asked each question once: a lost resume record would start the lead's call over
        assert sorted(asked, key=str) == sorted(
            [(None, "city"), (None, "nights"), ("trip-agent", "city"), ("trip-agent", "nights")], key=str
        )
        assert run.status == RunStatus.completed
        # Both calls finished with their answers: the lead's own and the member's
        assert _team_step_results(run).count("trip to Rome from Paris for 2 nights") >= 2
    finally:
        await lead_tools.close()
        await member_tools.close()


# ---------------------------------------------------------------------------
# Answered in code: elicitation_handler and tasks on a workflow step's agent
# ---------------------------------------------------------------------------


def _handler_workflow(tools: MCPTools, tool_name: str, arguments: dict) -> Workflow:
    agent = Agent(id="helper", name="Helper", model=CallOnceModel(tool_name, arguments), tools=[tools])
    return Workflow(id="helper-flow", name="Helper flow", steps=[Step(name="work", agent=agent)])


@pytest.mark.parametrize("question", ["form", "link"])
async def test_a_handler_answers_a_workflow_steps_question_with_the_run_that_asked(server_command, question):
    from fastmcp.client.elicitation import ElicitResult
    from mcp_types import ElicitRequestURLParams

    asked = []

    async def handler(message, response_type, params, context, run_context):
        asked.append(run_context.run_id)
        if isinstance(params, ElicitRequestURLParams):
            return ElicitResult(action="accept")
        return {"nights": 2} if "nights" in message.lower() else {"city": "Paris"}

    tool_name, arguments = ("plan_trip", {"city": "Rome"}) if question == "form" else ("connect_accounts", {})
    expected = "trip to Rome from Paris for 2 nights" if question == "form" else "replies: drive=accept, github=accept"
    tools = MCPTools(command=server_command, protocol_mode="auto", elicitation_handler=handler)
    try:
        run = await _handler_workflow(tools, tool_name, arguments).arun("go")
    finally:
        await tools.close()
    # Answered in code: the workflow never pauses
    assert run.status == RunStatus.completed
    assert _tool_results(run, tool_name) == [expected]
    # A step's agent runs with the workflow's run context: each question names the workflow run
    assert asked and set(asked) == {run.run_id}


@pytest.fixture
def tasks_server(tmp_path):
    from tests.unit.tools.test_mcp_tasks import SERVER_SOURCE

    path = tmp_path / "tasks_server.py"
    path.write_text(SERVER_SOURCE)
    mark = tmp_path / "mark.txt"
    return f"{__import__('sys').executable} {path} {mark}", mark


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("fastmcp_tasks") is None, reason="fastmcp-tasks not installed"
)
async def test_a_workflow_steps_task_asks_and_the_handler_answers(tasks_server):
    command, _ = tasks_server

    async def handler(message, response_type, params, context):
        return {"name": "Agno"}

    tools = MCPTools(command=command, enable_tasks=True, elicitation_handler=handler)
    try:
        run = await _handler_workflow(tools, "ask_name", {}).arun("say hello")
    finally:
        await tools.close()
    assert _tool_results(run, "ask_name") == ["hello Agno"]


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("fastmcp_tasks") is None, reason="fastmcp-tasks not installed"
)
async def test_cancelling_a_workflow_run_cancels_its_steps_task_on_the_server(tasks_server):
    import asyncio

    from tests.unit.tools.test_mcp_tasks import _wait_for_mark

    command, mark = tasks_server
    async with MCPTools(command=command, enable_tasks=True) as tools:
        workflow = _handler_workflow(tools, "slow", {"seconds": 30})
        run_ids: list = []

        async def run_workflow() -> None:
            async for event in workflow.arun("sleep", stream=True, stream_events=True):
                if getattr(event, "run_id", None) and not run_ids:
                    run_ids.append(event.run_id)

        running = asyncio.ensure_future(run_workflow())
        await asyncio.sleep(2)
        assert run_ids
        await workflow.acancel_run(run_ids[0])
        await asyncio.wait_for(asyncio.gather(running, return_exceptions=True), 15)
        assert await _wait_for_mark(mark) == "cancelled"


async def test_an_mcp_paused_result_for_a_workflow_never_carries_the_resume_record(server_command, tmp_path):
    import json

    from agno.os.mcp_results import build_run_tool_result
    from agno.run.utils import serialized_paused_requirements

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    workflow, tools = _workflow_worker(server_command, db, "plan_trip", {"city": "Rome"})
    try:
        run = await workflow.arun("plan my trip", session_id="s1")
        assert run.status == RunStatus.paused
        # The stored question holds the resume record, inside the step's executor requirements
        assert "resume_state" in json.dumps(run.to_dict(), default=str)

        # What the AgentOS MCP server's run_workflow returns: the question, without the resume record
        [paused] = serialized_paused_requirements(run)
        [asked] = paused["executor_requirements"]
        assert asked["tool_execution"]["tool_name"] == "plan_trip"
        assert asked["tool_execution"]["pause_source"] == "mcp_elicitation"
        assert "resume_state" not in json.dumps(paused, default=str)
        result = build_run_tool_result(run, "trimmed")
        assert "resume_state" not in json.dumps(result.structured_content, default=str)
    finally:
        await tools.close()


def _fill_open_questions(step_requirement: dict, value: Any) -> None:
    """Fill each open question's form, as a client does: field values only, nothing marked answered."""
    for question in step_requirement["executor_requirements"]:
        for schema in (question.get("user_input_schema"), question["tool_execution"].get("user_input_schema")):
            for field in schema or []:
                if field.get("value") is None:
                    field["value"] = value


@pytest.mark.parametrize("where", ["team", "member"])
def test_a_team_steps_question_is_answered_over_rest_with_field_values_only(server_command, tmp_path, where):
    import json

    from fastapi.testclient import TestClient

    from agno.os import AgentOS
    from tests.unit.tools.test_mcp_pause import _team_worker

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    team, tools = _team_worker(server_command, db, where, "plan_trip", {"city": "Rome"})
    team.db = None
    workflow = Workflow(id="trip-flow", name="Trip flow", steps=[Step(name="plan", team=team)], db=db)
    app = AgentOS(workflows=[workflow], telemetry=False).get_app()
    with TestClient(app) as client:
        created = client.post(
            "/workflows/trip-flow/runs", data={"message": "plan", "session_id": "s1", "stream": "false"}
        )
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["status"] == "PAUSED"
        run_id = body["run_id"]

        def open_step() -> dict:
            listed = client.get(f"/workflows/trip-flow/runs/{run_id}?session_id=s1").json()
            return listed["step_requirements"][-1]

        def asked_fields(step: dict) -> list:
            return [
                field["name"]
                for question in step["executor_requirements"]
                for field in question["tool_execution"].get("user_input_schema") or []
                if field.get("value") is None
            ]

        step = open_step()
        assert asked_fields(step) == ["city"]
        _fill_open_questions(step, "Paris")
        # Streamed, so the team's own tool call events are sent and stored too
        continued = client.post(
            f"/workflows/trip-flow/runs/{run_id}/continue",
            data={"step_requirements": json.dumps([step]), "session_id": "s1", "stream": "true"},
        )
        assert continued.status_code == 200, continued.text
        assert "resume_state" not in continued.text
        stored = client.get(f"/workflows/trip-flow/runs/{run_id}?session_id=s1")
        assert "resume_state" not in stored.text
        # The answered question is not asked again: the server's next one is
        step = open_step()
        assert asked_fields(step) == ["nights"]

        _fill_open_questions(step, 3)
        finished = client.post(
            f"/workflows/trip-flow/runs/{run_id}/continue",
            data={"step_requirements": json.dumps([step]), "session_id": "s1", "stream": "false"},
        )
        assert finished.status_code == 200, finished.text
        assert finished.json()["status"] == "COMPLETED"
    run = workflow.get_run_output(run_id, session_id="s1")
    assert "trip to Rome from Paris for 3 nights" in str(run.to_dict())
