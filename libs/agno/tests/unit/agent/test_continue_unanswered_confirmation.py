"""A call that nobody has answered is not rejected: the run pauses again and asks for it."""

import asyncio
import json
from typing import Optional

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.agent._run import _apply_requirement_tools
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse, ToolExecution, UserInputField
from agno.os import AgentOS
from agno.run import RunContext
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.cancel import cancel_run
from agno.run.requirement import RunRequirement
from agno.team import Team
from agno.tools import tool
from agno.workflow import Step, Workflow


class ScriptedModel(Model):
    """Make the calls in `turns[0]`, then those in `turns[1]`, then reply with the results.

    A call is the order to refund, or the name and the arguments of another tool.
    """

    def __init__(self, turns):
        super().__init__(id="scripted", provider="test")
        self.turns = turns

    def invoke(self, messages, tools=None, **kwargs):
        turn = sum(message.role == "assistant" for message in messages)
        if turn == len(self.turns):
            results = [str(message.content) for message in messages if message.role == "tool"]
            return ModelResponse(role="assistant", content=" | ".join(results), response_usage=MessageMetrics())
        named = [call if isinstance(call, tuple) else ("refund", {"order": call}) for call in self.turns[turn]]
        calls = [
            {
                "id": f"{name}-{turn}-{arguments.get('order', i)}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for i, (name, arguments) in enumerate(named)
        ]
        return ModelResponse(role="assistant", tool_calls=calls, response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


@pytest.fixture
def refunded():
    return []


@pytest.fixture
def shop(tmp_path, refunded):
    @tool(requires_confirmation=True)
    def refund(order: str) -> str:
        """Refund an order."""
        refunded.append(order)
        return f"refunded {order}"

    def build(turns, kind=Agent, id="shop", tools=(), **arguments):
        db = SqliteDb(db_file=str(tmp_path / "runs.db"))
        return kind(id=id, model=ScriptedModel(turns), tools=[refund, *tools], db=db, **arguments)

    return build


@pytest.fixture
def ship():
    @tool(external_execution=True)
    def ship(order: str) -> str:
        """Ship an order."""

    return ship


@pytest.fixture
def notes():
    return []


@pytest.fixture
def pack(notes):
    @tool(requires_user_input=True, user_input_fields=["note"])
    def pack(order: str, note: Optional[str] = None) -> str:
        """Pack an order with a note from the user."""
        notes.append(note)
        return f"packed {order}"

    return pack


def send(runner, run_id, requirements, mode="sync"):
    """Continue the run in one of the four ways and return it."""
    arguments = {"run_id": run_id, "session_id": "s", "requirements": requirements}
    if mode == "sync":
        return runner.continue_run(**arguments)
    if mode == "async":
        return asyncio.run(runner.acontinue_run(**arguments))
    arguments |= {"stream": True, "yield_run_output": True}
    if mode == "stream":
        return list(runner.continue_run(**arguments))[-1]

    async def last():
        return [event async for event in runner.acontinue_run(**arguments)][-1]

    return asyncio.run(last())


MODES = pytest.mark.parametrize("mode", ["sync", "stream", "async", "async stream"])


def waiting(run):
    return [r.tool_execution.tool_args["order"] for r in run.requirements if r.needs_confirmation]


@MODES
@pytest.mark.parametrize("sent", ["both requirements", "the answered one"])
def test_an_answer_to_one_of_two_calls_leaves_the_other_open(shop, refunded, mode, sent):
    agent = shop([["A", "B"]])
    paused = agent.run("Refund A and B", session_id="s")
    paused.requirements[0].confirm()
    requirements = paused.requirements if sent == "both requirements" else paused.requirements[:1]
    again = send(agent, paused.run_id, requirements, mode)
    assert again.status == RunStatus.paused and waiting(again) == ["B"] and refunded == ["A"]

    next(r for r in again.requirements if r.needs_confirmation).confirm()
    done = send(agent, paused.run_id, again.requirements, mode)
    assert done.status == RunStatus.completed and refunded == ["A", "B"]
    assert done.content == "refunded A | refunded B"


@MODES
@pytest.mark.parametrize("kind", [Agent, Team])
def test_an_answer_sent_twice_does_not_answer_the_next_call(shop, refunded, mode, kind):
    runner = shop([["A"], ["B"]], kind, **({"members": []} if kind is Team else {}))
    paused = runner.run("Refund A, then B", session_id="s")
    paused.requirements[0].confirm()
    first = list(paused.requirements)
    assert waiting(send(runner, paused.run_id, first, mode)) == ["B"]

    again = send(runner, paused.run_id, first, mode)
    assert again.status == RunStatus.paused and waiting(again) == ["B"] and refunded == ["A"]

    next(r for r in again.requirements if r.needs_confirmation).confirm()
    done = send(runner, paused.run_id, again.requirements, mode)
    assert done.status == RunStatus.completed and refunded == ["A", "B"]


@MODES
def test_a_rejection_still_reaches_the_model(shop, refunded, mode):
    agent = shop([["A", "B"]])
    paused = agent.run("Refund A and B", session_id="s")
    paused.requirements[0].confirm()
    paused.requirements[1].reject("Not B")
    done = send(agent, paused.run_id, paused.requirements, mode)
    assert done.status == RunStatus.completed and refunded == ["A"]
    assert done.content == "refunded A | Not B"


@MODES
@pytest.mark.parametrize("first", ["both requirements", "the answered one"])
@pytest.mark.parametrize("second", ["both requirements", "the answered one"])
def test_an_answer_to_one_call_of_a_member_leaves_its_other_call_open(shop, refunded, mode, first, second):
    delegate = ("delegate_task_to_member", {"member_id": "shop", "task": "Refund A and B"})
    team = shop([[delegate]], Team, id="desk", members=[shop([["A", "B"]])])
    paused = team.run("Refund A and B", session_id="s")
    paused.requirements[0].confirm()
    requirements = paused.requirements if first == "both requirements" else paused.requirements[:1]
    again = send(team, paused.run_id, requirements, mode)
    assert again.status == RunStatus.paused and waiting(again) == ["B"] and refunded == []

    left = next(r for r in again.requirements if r.needs_confirmation)
    left.confirm()
    requirements = again.requirements if second == "both requirements" else [left]
    done = send(team, paused.run_id, requirements, mode)
    assert done.status == RunStatus.completed and refunded == ["A", "B"]


@MODES
def test_an_answer_beside_an_external_call_without_a_result_runs_once(shop, refunded, ship, mode):
    agent = shop([["A", ("ship", {"order": "S"})]], tools=[ship])
    paused = agent.run("Refund A, ship S", session_id="s")
    refund = next(r for r in paused.requirements if r.needs_confirmation)
    refund.confirm()

    for _ in range(2):
        again = send(agent, paused.run_id, [RunRequirement.from_dict(refund.to_dict())], mode)
        assert again.status == RunStatus.paused and refunded == ["A"]
    external = next(r for r in again.requirements if not r.is_resolved())
    external.set_external_execution_result("shipped S")
    done = send(agent, paused.run_id, [RunRequirement.from_dict(refund.to_dict()), external], mode)
    assert done.status == RunStatus.completed and refunded == ["A"] and "shipped S" in done.content


@MODES
@pytest.mark.parametrize("model_value", [{}, {"note": "from the model"}], ids=["a blank field", "the model's value"])
def test_an_input_sent_twice_without_the_flag_runs_once_beside_an_external_call(
    shop, notes, pack, ship, mode, model_value
):
    agent = shop([[("pack", {"order": "P", **model_value}), ("ship", {"order": "S"})]], tools=[pack, ship])
    paused = agent.run("Pack P, ship S", session_id="s")
    packing = next(r for r in paused.requirements if r.needs_user_input)
    packing.provide_user_input({"note": "gift"})
    packing.tool_execution.answered = None

    for _ in range(2):
        again = send(agent, paused.run_id, [RunRequirement.from_dict(packing.to_dict())], mode)
        assert again.status == RunStatus.paused and notes == ["gift"]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_an_external_call_without_a_result_is_refused_when_nothing_is_answered(shop, notes, pack, ship, mode):
    agent = shop([[("pack", {"order": "P"}), ("ship", {"order": "S"})]], tools=[pack, ship])
    paused = agent.run("Pack P, ship S", session_id="s")
    with pytest.raises(ValueError, match="requires external execution"):
        send(agent, paused.run_id, paused.requirements, mode)
    assert notes == []


def test_a_workflow_step_keeps_an_external_call_open_beside_an_answer(shop, refunded, ship, tmp_path):
    steps = [Step(name="refunds", agent=shop([["A", ("ship", {"order": "S"})]], tools=[ship]))]
    workflow = Workflow(name="desk", steps=steps, db=SqliteDb(db_file=str(tmp_path / "workflow.db")))
    paused = workflow.run("Refund A, ship S", session_id="s")

    asked = [RunRequirement.from_dict(call) for call in paused.step_requirements[-1].executor_requirements]
    refund = next(call for call in asked if call.needs_confirmation)
    external = next(call for call in asked if call.needs_external_execution)
    refund.confirm()

    def answer(call):
        run = workflow.get_run(paused.run_id, session_id="s")
        run.steps_requiring_executor_resolution[0].executor_requirements = [RunRequirement.from_dict(call.to_dict())]
        return workflow.continue_run(run)

    for _ in range(2):
        assert answer(refund).status == RunStatus.paused and refunded == ["A"]
    external.set_external_execution_result("shipped S")
    assert answer(external).status == RunStatus.completed and refunded == ["A"]


@MODES
def test_an_input_sent_without_its_fields_stays_open(shop, refunded, notes, pack, mode):
    agent = shop([["A", ("pack", {"order": "P"})]], tools=[pack])
    paused = agent.run("Refund A, pack P", session_id="s")
    sent = next(r for r in paused.requirements if r.needs_user_input).to_dict()
    sent["user_input_schema"] = sent["tool_execution"]["user_input_schema"] = None

    again = send(agent, paused.run_id, [RunRequirement.from_dict(sent)], mode)
    assert again.status == RunStatus.paused and notes == [] and refunded == []
    refund = next(r for r in again.requirements if r.needs_confirmation)
    refund.confirm()
    packing = next(r for r in again.requirements if r.needs_user_input)
    packing.provide_user_input({"note": "gift"})
    assert send(agent, paused.run_id, again.requirements, mode).status == RunStatus.completed
    assert notes == ["gift"] and refunded == ["A"]


@pytest.mark.parametrize("stream", [False, True])
def test_an_answer_to_one_call_of_a_workflow_step_leaves_its_other_call_open(shop, refunded, tmp_path, stream):
    steps = [Step(name="refunds", agent=shop([["A", "B"]]))]
    workflow = Workflow(name="desk", steps=steps, db=SqliteDb(db_file=str(tmp_path / "workflow.db")))
    paused = workflow.run("Refund A and B", session_id="s")

    def answer(run, order):
        step = run.steps_requiring_executor_resolution[0]
        calls = [RunRequirement.from_dict(call) for call in step.executor_requirements]
        step.executor_requirements = [call for call in calls if call.tool_execution.tool_args["order"] == order]
        step.executor_requirements[0].confirm()
        if not stream:
            return workflow.continue_run(run)
        list(workflow.continue_run(run, stream=True))
        return workflow.get_run(run.run_id, session_id="s")

    again = answer(paused, "A")
    assert again.status == RunStatus.paused and refunded == ["A"]
    assert answer(again, "B").status == RunStatus.completed and refunded == ["A", "B"]


def test_a_workflow_step_asks_for_the_next_call_after_an_earlier_one_was_sent_again(
    shop, refunded, notes, pack, tmp_path
):
    agent = shop([[("pack", {"order": "P"}), "A"], ["B"]], tools=[pack])
    db = SqliteDb(db_file=str(tmp_path / "workflow.db"))
    workflow = Workflow(name="desk", steps=[Step(name="refunds", agent=agent)], db=db)
    run = workflow.run("Pack P, refund A and B", session_id="s")
    first = run.steps_requiring_executor_resolution[0].executor_requirements

    def open_calls():
        calls = run.steps_requiring_executor_resolution[0].executor_requirements
        return [RunRequirement.from_dict(call) for call in calls]

    packed = RunRequirement.from_dict(first[0])
    packed.tool_execution.user_input_schema[-1].value = "fragile"
    refund = RunRequirement.from_dict(first[1])
    refund.confirm()
    for sent in ([packed], [RunRequirement.from_dict(first[0]), refund], [RunRequirement.from_dict(first[0])]):
        run.steps_requiring_executor_resolution[0].executor_requirements = sent
        workflow.continue_run(run)
        run = workflow.get_run(run.run_id, session_id="s")
    assert run.status == RunStatus.paused and notes == ["fragile"] and refunded == ["A"]
    assert [call.tool_execution.tool_args["order"] for call in open_calls()] == ["B"]
    record = [RunRequirement.from_dict(call) for step in run.step_requirements for call in step.executor_requirements]
    assert [call.tool_execution.tool_args["order"] for call in record if call.is_resolved()] == ["P", "A"]


@pytest.mark.parametrize("model_value", [{}, {"note": "from the model"}], ids=["a blank field", "the model's value"])
def test_a_workflow_step_does_not_ask_twice_for_an_input_that_the_user_left_unchanged(
    shop, refunded, notes, pack, tmp_path, model_value
):
    agent = shop([[("pack", {"order": "P", **model_value})], ["D"]], tools=[pack])
    db = SqliteDb(db_file=str(tmp_path / "workflow.db"))
    workflow = Workflow(name="desk", steps=[Step(name="refunds", agent=agent)], db=db)
    run = workflow.run("Pack P, refund D", session_id="s")
    workflow.continue_run(run)
    run = workflow.get_run(run.run_id, session_id="s")
    (step,) = run.steps_requiring_executor_resolution
    (call,) = [RunRequirement.from_dict(call) for call in step.executor_requirements]
    assert call.tool_execution.tool_args["order"] == "D" and notes == [model_value.get("note")]

    call.confirm()
    step.executor_requirements = [call]
    workflow.continue_run(run)
    done = workflow.get_run(run.run_id, session_id="s")
    assert done.status == RunStatus.completed and refunded == ["D"]
    assert done.steps_requiring_executor_resolution == []


@MODES
@pytest.mark.parametrize("first", [["A", "E"], ["E"], ["C"]], ids=" and ".join)
def test_a_team_waits_for_its_own_calls_and_those_of_its_members(shop, refunded, mode, first):
    delegations = [("delegate_task_to_member", {"member_id": m, "task": "Refund"}) for m in ("shop", "store")]
    members = [shop([["A", "B"]]), shop([["C"]], id="store")]
    team = shop([[*delegations, "E"]], Team, id="desk", members=members)
    paused = team.run("Refund A, B, C and E", session_id="s")

    def confirm(run, orders):
        requirements = [r for r in run.requirements if r.tool_execution.tool_args["order"] in orders]
        for requirement in requirements:
            requirement.confirm()
        return send(team, run.run_id, requirements, mode)

    again = confirm(paused, first)
    left = {"A", "B", "C", "E"} - set(first)
    assert again.status == RunStatus.paused and set(waiting(again)) == left and refunded == []

    done = confirm(again, left)
    assert done.status == RunStatus.completed and sorted(refunded) == ["A", "B", "C", "E"]


@MODES
def test_an_answer_to_one_call_keeps_the_requirement_of_an_external_call(shop, refunded, ship, mode):
    agent = shop([["A", "B", ("ship", {"order": "C"})]], tools=[ship])
    paused = agent.run("Refund A and B, ship C", session_id="s")
    paused.requirements[0].confirm()
    again = send(agent, paused.run_id, paused.requirements[:1], mode)
    assert again.status == RunStatus.paused and waiting(again) == ["B"] and refunded == ["A"]

    next(r for r in again.requirements if r.needs_confirmation).confirm()
    next(r for r in again.requirements if r.needs_external_execution).set_external_execution_result("shipped C")
    done = send(agent, paused.run_id, again.requirements, mode)
    assert done.status == RunStatus.completed and refunded == ["A", "B"]
    assert done.content == "refunded A | refunded B | shipped C"


@MODES
def test_two_answers_sent_with_the_first_list_do_not_undo_each_other(shop, refunded, mode):
    agent = shop([["A", "B"]])
    paused = agent.run("Refund A and B", session_id="s")
    first = [requirement.to_dict() for requirement in paused.requirements]

    def confirm(index):
        requirements = [RunRequirement.from_dict(requirement) for requirement in first]
        requirements[index].confirm()
        return send(agent, paused.run_id, requirements, mode)

    assert waiting(confirm(0)) == ["B"]
    assert confirm(1).status == RunStatus.completed and refunded == ["A", "B"]


@pytest.mark.parametrize("sent", ["an answer", "only the value"])
def test_the_first_list_sent_again_keeps_an_input_and_a_result(shop, refunded, notes, pack, ship, sent):
    agent = shop([["A", ("pack", {"order": "P"}), ("ship", {"order": "S"})]], tools=[pack, ship])
    paused = agent.run("Refund A, pack P, ship S", session_id="s")
    first = [requirement.to_dict() for requirement in paused.requirements]
    question = next(r for r in paused.requirements if r.needs_user_input)
    question.provide_user_input({"note": "fragile"})
    if sent == "only the value":
        question.tool_execution.answered = None
    next(r for r in paused.requirements if r.needs_external_execution).set_external_execution_result("shipped S")
    assert waiting(send(agent, paused.run_id, paused.requirements)) == ["A"] and notes == ["fragile"]

    requirements = [RunRequirement.from_dict(requirement) for requirement in first]
    next(r for r in requirements if r.needs_confirmation).confirm()
    done = send(agent, paused.run_id, requirements)
    assert done.status == RunStatus.completed and refunded == ["A"] and notes == ["fragile"]
    assert "shipped S" in done.content


@pytest.mark.parametrize(
    "given, answered",
    [
        ({"note": "fragile", "ribbon": "red"}, None),
        ({"note": "fragile"}, None),
        ({"note": None, "ribbon": "red"}, True),
    ],
    ids=["a corrected field", "one of two fields", "a cleared field"],
)
def test_the_first_list_sent_again_keeps_a_field_that_the_user_changed(shop, given, answered):
    calls = []

    @tool(requires_user_input=True, user_input_fields=["note", "ribbon"])
    def wrap(order: str, note: Optional[str] = None, ribbon: Optional[str] = None) -> str:
        """Wrap an order."""
        calls.append((note, ribbon))
        return f"wrapped {order}"

    agent = shop([["A", ("wrap", {"order": "W", "note": "from the model"})]], tools=[wrap])
    paused = agent.run("Refund A, wrap W", session_id="s")
    first = [requirement.to_dict() for requirement in paused.requirements]
    question = next(r for r in paused.requirements if r.needs_user_input)
    question.provide_user_input(given)
    question.tool_execution.answered = answered
    wrapped = [(given.get("note"), given.get("ribbon"))]
    assert waiting(send(agent, paused.run_id, paused.requirements)) == ["A"] and calls == wrapped

    requirements = [RunRequirement.from_dict(requirement) for requirement in first]
    next(r for r in requirements if r.needs_confirmation).confirm()
    done = send(agent, paused.run_id, requirements)
    assert done.status == RunStatus.completed and calls == wrapped


def test_two_calls_of_one_input_tool_keep_their_own_answers(shop, refunded, notes, pack):
    agent = shop([["A", ("pack", {"order": "P"}), ("pack", {"order": "Q"})]], tools=[pack])
    paused = agent.run("Refund A, pack P and Q", session_id="s")
    first = [requirement.to_dict() for requirement in paused.requirements]
    requirements = [RunRequirement.from_dict(requirement) for requirement in first]
    for question, note in zip([r for r in requirements if r.needs_user_input], ["fragile", "heavy"]):
        question.provide_user_input({"note": note})
    assert waiting(send(agent, paused.run_id, requirements)) == ["A"] and notes == ["fragile", "heavy"]

    requirements = [RunRequirement.from_dict(requirement) for requirement in first]
    next(r for r in requirements if r.needs_confirmation).confirm()
    done = send(agent, paused.run_id, requirements)
    assert done.status == RunStatus.completed and refunded == ["A"] and notes == ["fragile", "heavy"]


def test_a_list_that_the_user_extended_reaches_the_tool(shop):
    calls = []

    @tool(requires_user_input=True, user_input_fields=["items"])
    def pick(order: str, items: list[str]) -> str:
        """Pick the items of an order."""
        calls.append(items)
        return f"picked {order}"

    agent = shop([["A", ("pick", {"order": "K", "items": ["cup"]})]], tools=[pick])
    paused = agent.run("Refund A, pick K", session_id="s")
    question = next(r for r in paused.requirements if r.needs_user_input)
    question.tool_execution.user_input_schema[-1].value.append("plate")
    again = send(agent, paused.run_id, [question])
    assert waiting(again) == ["A"] and calls == [["cup", "plate"]]


@MODES
def test_a_client_that_answers_the_first_open_call_reaches_the_end(shop, refunded, notes, pack, mode):
    agent = shop([[("pack", {"order": "P"}), "A"], ["B"]], tools=[pack])
    run = agent.run("Pack P, refund A and B", session_id="s")
    for _ in range(3):
        call = run.active_requirements[0]
        if call.needs_confirmation:
            call.confirm()
        else:
            call.tool_execution.user_input_schema[-1].value = "fragile"
        run = send(agent, run.run_id, [call], mode)
    assert run.status == RunStatus.completed and notes == ["fragile"] and refunded == ["A", "B"]


def test_a_loop_over_the_open_calls_of_a_run_object_reaches_the_end(shop, refunded, notes, pack):
    agent = shop([[("pack", {"order": "P"}), "A"]], tools=[pack])
    run = agent.run("Pack P, refund A", session_id="s")
    for _ in range(2):
        call = run.active_requirements[0]
        if call.needs_confirmation:
            call.confirm()
        else:
            call.tool_execution.user_input_schema[-1].value = "fragile"
        run = agent.continue_run(run_response=run, session_id="s")
    assert run.status == RunStatus.completed and notes == ["fragile"] and refunded == ["A"]


@MODES
def test_a_rejected_call_is_not_open_while_another_one_waits(shop, refunded, mode):
    agent = shop([["A", "B"]])
    paused = agent.run("Refund A and B", session_id="s")
    first = [requirement.to_dict() for requirement in paused.requirements]
    paused.requirements[0].reject("Not A")
    assert waiting(send(agent, paused.run_id, paused.requirements[:1], mode)) == ["B"]

    again = send(agent, paused.run_id, [RunRequirement.from_dict(first[0])], mode)
    assert again.status == RunStatus.paused and waiting(again) == ["B"] and refunded == []


@MODES
def test_a_run_cancelled_during_a_call_does_not_pause_again(shop, refunded, mode):
    @tool(requires_confirmation=True)
    def close(order: str, run_context: RunContext) -> str:
        """Close an order."""
        cancel_run(run_context.run_id)
        return f"closed {order}"

    agent = shop([[("close", {"order": "A"}), "B"]], tools=[close])
    paused = agent.run("Close A, refund B", session_id="s")
    paused.requirements[0].confirm()
    send(agent, paused.run_id, paused.requirements, mode)
    run = agent.get_run_output(run_id=paused.run_id, session_id="s")
    assert run.status == RunStatus.cancelled and refunded == []


@MODES
@pytest.mark.parametrize("owner", ["a member", "the team"])
def test_a_team_keeps_an_input_and_a_result_until_all_calls_are_answered(
    shop, refunded, notes, pack, ship, mode, owner
):
    calls = [("pack", {"order": "P"}), ("ship", {"order": "S"})]
    delegations = [("delegate_task_to_member", {"member_id": m, "task": "Do it"}) for m in ("shop", "store")]
    store = shop([["A"]], id="store")
    if owner == "a member":
        members = [shop([calls], tools=[pack, ship]), store]
        team = shop([delegations], Team, id="desk", members=members)
    else:
        team = shop([[*calls, delegations[1]]], Team, id="desk", members=[store], tools=[pack, ship])
    paused = team.run("Refund A, pack P, ship S", session_id="s")
    answered = [r for r in paused.requirements if not r.needs_confirmation]
    next(r for r in answered if r.needs_user_input).provide_user_input({"note": "fragile"})
    next(r for r in answered if r.needs_external_execution).set_external_execution_result("shipped S")
    again = send(team, paused.run_id, answered, mode)
    assert again.status == RunStatus.paused and waiting(again) == ["A"] and notes == []

    left = next(r for r in again.requirements if r.needs_confirmation)
    left.confirm()
    done = send(team, paused.run_id, [left], mode)
    assert done.status == RunStatus.completed and refunded == ["A"] and notes == ["fragile"]
    assert "shipped S" in done.content


def test_a_question_asked_mid_call_takes_its_answer_when_an_earlier_call_had_the_same_id():
    earlier = ToolExecution(tool_call_id="call_0", requires_confirmation=True, confirmed=True, result="refunded A")
    question = {"tool_call_id": "call_0", "requires_user_input": True, "pause_source": "mcp"}
    asking = ToolExecution(**question, user_input_schema=[UserInputField(name="note", field_type=str)])
    run = RunOutput(run_id="r", tools=[earlier, asking], requirements=[RunRequirement(tool_execution=asking)])

    filled = ToolExecution(**question, user_input_schema=[UserInputField(name="note", field_type=str, value="fragile")])
    _apply_requirement_tools(run, [RunRequirement(tool_execution=filled, id=run.requirements[0].id)])
    assert run.tools == [earlier, asking] and asking.answered is True
    assert asking.user_input_schema[0].value == "fragile"


@MODES
def test_a_continue_without_answers_leaves_the_call_open(shop, refunded, mode):
    agent = shop([["A"]])
    paused = agent.run("Refund A", session_id="s")
    again = send(agent, paused.run_id, [], mode)
    assert again.status == RunStatus.paused and waiting(again) == ["A"] and refunded == []


@pytest.mark.parametrize("status", ["rejected", "expired", "cancelled"])
def test_an_approval_that_was_not_given_ends_the_wait(tmp_path, refunded, status):
    @approval
    @tool(requires_confirmation=True)
    def refund(order: str) -> str:
        """Refund an order."""
        refunded.append(order)
        return f"refunded {order}"

    db = SqliteDb(db_file=str(tmp_path / "approvals.db"))
    agent = Agent(model=ScriptedModel([["A"]]), tools=[refund], db=db)
    paused = agent.run("Refund A", session_id="s")
    db.update_approval(db.get_approvals(run_id=paused.run_id)[0][0]["id"], status=status)
    done = agent.continue_run(run_id=paused.run_id, session_id="s")
    assert done.status == RunStatus.completed and refunded == []


def test_an_answer_delivered_twice_to_agent_os_leaves_the_next_call_open(shop, refunded):
    client = TestClient(AgentOS(agents=[shop([["A"], ["B"]])]).get_app())
    form = {"message": "Refund A, then B", "session_id": "s", "stream": "false"}
    paused = client.post("/agents/shop/runs", data=form).json()

    def confirm(run, order):
        calls = [{**call, "confirmed": True} for call in run["tools"] if call["tool_args"]["order"] == order]
        form = {"tools": json.dumps(calls), "session_id": "s", "stream": "false"}
        return client.post(f"/agents/shop/runs/{paused['run_id']}/continue", data=form).json()

    confirm(paused, "A")
    again = confirm(paused, "A")
    assert again["status"] == "PAUSED" and refunded == ["A"]
    assert confirm(again, "B")["status"] == "COMPLETED" and refunded == ["A", "B"]


def test_a_result_sent_to_agent_os_is_kept_while_a_confirmation_is_open(shop, refunded, ship):
    client = TestClient(AgentOS(agents=[shop([["A", ("ship", {"order": "S"})]], tools=[ship])]).get_app())
    form = {"message": "Refund A, ship S", "session_id": "s", "stream": "false"}
    paused = client.post("/agents/shop/runs", data=form).json()

    def answer(run, name, **values):
        calls = [{**call, **values} for call in run["tools"] if call["tool_name"] == name]
        form = {"tools": json.dumps(calls), "session_id": "s", "stream": "false"}
        return client.post(f"/agents/shop/runs/{paused['run_id']}/continue", data=form).json()

    again = answer(paused, "ship", result="shipped S")
    assert again["status"] == "PAUSED" and refunded == []
    done = answer(again, "refund", confirmed=True)
    assert done["status"] == "COMPLETED" and refunded == ["A"] and "shipped S" in done["content"]


def test_an_answer_sent_twice_to_agent_os_runs_once_beside_an_external_call(shop, refunded, ship):
    client = TestClient(AgentOS(agents=[shop([["A", ("ship", {"order": "S"})]], tools=[ship])]).get_app())
    form = {"message": "Refund A, ship S", "session_id": "s", "stream": "false"}
    paused = client.post("/agents/shop/runs", data=form).json()

    def answer(name, **values):
        calls = [{**call, **values} for call in paused["tools"] if call["tool_name"] == name]
        form = {"tools": json.dumps(calls), "session_id": "s", "stream": "false"}
        return client.post(f"/agents/shop/runs/{paused['run_id']}/continue", data=form).json()

    for _ in range(2):
        assert answer("refund", confirmed=True)["status"] == "PAUSED" and refunded == ["A"]
    done = answer("ship", result="shipped S")
    assert done["status"] == "COMPLETED" and refunded == ["A"] and "shipped S" in done["content"]


def test_an_answer_delivered_twice_to_a_workflow_of_agent_os_runs_its_call_once(shop, refunded, tmp_path):
    steps = [Step(name="refunds", agent=shop([["A"], ["B"]]))]
    workflow = Workflow(id="desk", name="desk", steps=steps, db=SqliteDb(db_file=str(tmp_path / "workflow.db")))
    client = TestClient(AgentOS(workflows=[workflow]).get_app())
    form = {"message": "Refund A, then B", "session_id": "s", "stream": "false"}
    paused = client.post("/workflows/desk/runs", data=form).json()

    def confirm(run):
        steps = json.loads(json.dumps(run["step_requirements"]))
        for call in steps[-1]["executor_requirements"]:
            call["confirmation"] = call["tool_execution"]["confirmed"] = True
        form = {"step_requirements": json.dumps(steps), "session_id": "s", "stream": "false"}
        return client.post(f"/workflows/desk/runs/{paused['run_id']}/continue", data=form).json()

    confirm(paused)
    again = confirm(paused)
    assert again["status"] == "PAUSED" and refunded == ["A"]
    assert confirm(again)["status"] == "COMPLETED" and refunded == ["A", "B"]
