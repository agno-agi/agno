"""Regression tests for issue #11144.

``UserInputField.to_dict()`` read ``field_type.__name__``, which a PEP 604
annotation such as ``int | None`` does not have (``types.UnionType``). The user
input schema is serialized while a paused run is written to the database, so the
upsert raised, was caught and logged as a warning, and the run was never stored:
the caller saw a healthy paused run that no other process could resume.

The unit-level serialization case lives in ``tests/unit/tools/test_functions.py``.
These tests cover the failure the user actually hit, with SQLite as a real DB so
the write happens end-to-end:

1. the paused run is readable back from the runs table, and
2. ``continue_run(run_id=...)`` finds it instead of raising ``RunNotFoundError``.

Both the sync and async run paths are covered, since each persists separately.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any, AsyncIterator, Iterator, List, Optional, Tuple, Union

import pytest

from agno.agent.agent import Agent
from agno.db.sqlite.sqlite import SqliteDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus
from agno.tools.decorator import tool
from agno.tools.function import UserInputField

_ORDERED: List[str] = []
_SENT: List[str] = []


@tool(requires_user_input=True, user_input_fields=["quantity"])
def place_order(item: str, quantity: int | None = None) -> str:
    """Place an order.

    Args:
        item (str): What to order.
        quantity (int | None): How many to order, supplied by the human.
    """
    _ORDERED.append(f"{quantity} x {item}")
    return f"Ordered {quantity} x {item}"


@tool(requires_user_input=True)
def send_message(to_address: str, body: str) -> str:
    """Send a message, with every field supplied by the human.

    Args:
        to_address (str): Recipient, supplied by the human.
        body (str): Message body, supplied by the human.
    """
    _SENT.append(f"{to_address}: {body}")
    return f"Sent to {to_address}"


class ScriptedModel(Model):
    """Offline model replaying a fixed script of tool calls and messages."""

    def __init__(self, script: List[Tuple[str, Any]]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._script = script
        self._turn = 0

    def _next(self) -> ModelResponse:
        step = self._script[min(self._turn, len(self._script) - 1)]
        self._turn += 1
        response = ModelResponse(role="assistant")
        if step[0] == "tool":
            _, name, arguments, call_id = step
            response.tool_calls = [
                {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
            ]
        else:
            response.content = step[1]
        response.response_usage = MessageMetrics(input_tokens=10, output_tokens=5, total_tokens=15)
        return response

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next()

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next()

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next()

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next()

    def parse_args(self, *args, **kwargs) -> dict:
        return {}

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return self._next()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._next()


def _build_agent(
    db_file: str, script: Optional[List[Tuple[str, Any]]] = None, tools: Optional[List[Any]] = None
) -> Tuple[Agent, SqliteDb]:
    db = SqliteDb(db_file=db_file)
    agent = Agent(
        model=ScriptedModel(
            script or [("tool", "place_order", {"item": "widget"}, "call-1"), ("text", "Order placed.")]
        ),
        tools=tools or [place_order],
        db=db,
        telemetry=False,
    )
    return agent, db


def _injected_script() -> List[Tuple[str, Any]]:
    # The model fills the user-only ``quantity`` field itself (prompt
    # injection): the value must never be treated as the user's answer.
    return [("tool", "place_order", {"item": "widget", "quantity": 99}, "call-1"), ("text", "Order placed.")]


def _answer(run_output, value: int) -> None:
    """Fill every pending user input field, as a caller or UI would."""
    for requirement in run_output.active_requirements or []:
        if requirement.needs_user_input:
            for field in requirement.user_input_schema or []:
                if field.value is None:
                    field.value = value


def test_paused_union_annotated_run_persists_and_resumes():
    _ORDERED.clear()
    with tempfile.TemporaryDirectory() as directory:
        agent, db = _build_agent(str(Path(directory) / "orders.db"))

        paused = agent.run("Order a widget.", session_id="orders")
        assert paused.status == RunStatus.paused

        # 1. The paused run has to reach the runs table; the upsert failure was
        #    swallowed as a warning, so only a read-back exposes it.
        assert db.get_run(paused.run_id) is not None, "the paused run was not persisted"

        # 2. Resuming by run_id is what a separate request or process does.
        _answer(paused, 3)
        resumed = agent.continue_run(run_id=paused.run_id, session_id="orders", requirements=paused.requirements)

        assert resumed.status == RunStatus.completed
        assert _ORDERED == ["3 x widget"]
        db.close()


@pytest.mark.asyncio
async def test_paused_union_annotated_run_persists_and_resumes_async():
    _ORDERED.clear()
    with tempfile.TemporaryDirectory() as directory:
        agent, db = _build_agent(str(Path(directory) / "orders.db"))

        paused = await agent.arun("Order a widget.", session_id="orders")
        assert paused.status == RunStatus.paused
        assert db.get_run(paused.run_id) is not None, "the paused run was not persisted"

        _answer(paused, 3)
        resumed = await agent.acontinue_run(run_id=paused.run_id, session_id="orders", requirements=paused.requirements)

        assert resumed.status == RunStatus.completed
        assert _ORDERED == ["3 x widget"]
        db.close()


def test_model_supplied_user_input_value_is_not_treated_as_answer():
    """Regression test for issue #12195.

    A model-supplied value for a user-only field must never be treated as the
    user's answer: the run has to ask the user for it, and the tool has to run
    with the user's value, not the model's.
    """
    _ORDERED.clear()
    with tempfile.TemporaryDirectory() as directory:
        agent, db = _build_agent(str(Path(directory) / "orders.db"), script=_injected_script())

        paused = agent.run("Order a widget.", session_id="orders")
        assert paused.status == RunStatus.paused

        # The model's quantity must not survive the pause: the only field the
        # user is asked for is the one without a value.
        pending = [
            field.name
            for requirement in paused.active_requirements or []
            if requirement.needs_user_input
            for field in requirement.user_input_schema or []
            if field.value is None
        ]
        assert pending == ["quantity"]

        _answer(paused, 3)
        resumed = agent.continue_run(run_id=paused.run_id, session_id="orders", requirements=paused.requirements)

        assert resumed.status == RunStatus.completed
        assert _ORDERED == ["3 x widget"]
        db.close()


def test_continue_without_user_answer_rejects_tool_call():
    """Regression test for issue #12195.

    Continuing a run without supplying a user-only field must reject the tool
    call instead of running the tool with the model-chosen (or missing) value.
    """
    _ORDERED.clear()
    with tempfile.TemporaryDirectory() as directory:
        agent, db = _build_agent(str(Path(directory) / "orders.db"), script=_injected_script())

        paused = agent.run("Order a widget.", session_id="orders")
        assert paused.status == RunStatus.paused

        # Continue without answering: the tool must not run.
        resumed = agent.continue_run(run_id=paused.run_id, session_id="orders", requirements=paused.requirements)

        assert resumed.status == RunStatus.completed
        assert _ORDERED == []
        tool_errors = [
            message.content
            for message in resumed.messages or []
            if getattr(message, "tool_call_error", False)
        ]
        assert any("required user input was not provided" in (content or "") for content in tool_errors)
        db.close()


@pytest.mark.asyncio
async def test_model_supplied_user_input_value_is_not_treated_as_answer_async():
    """Regression test for issue #12195, async run path."""
    _ORDERED.clear()
    with tempfile.TemporaryDirectory() as directory:
        agent, db = _build_agent(str(Path(directory) / "orders.db"), script=_injected_script())

        paused = await agent.arun("Order a widget.", session_id="orders")
        assert paused.status == RunStatus.paused

        pending = [
            field.name
            for requirement in paused.active_requirements or []
            if requirement.needs_user_input
            for field in requirement.user_input_schema or []
            if field.value is None
        ]
        assert pending == ["quantity"]

        _answer(paused, 3)
        resumed = await agent.acontinue_run(
            run_id=paused.run_id, session_id="orders", requirements=paused.requirements
        )

        assert resumed.status == RunStatus.completed
        assert _ORDERED == ["3 x widget"]
        db.close()


def test_bare_requires_user_input_asks_for_every_field():
    """Regression test for issue #12195, bare ``requires_user_input=True``.

    An empty ``user_input_fields`` means every parameter is provided by the
    user: none are shown to the model, a model-supplied value for any of them
    is dropped at pause time, and continuing without answers rejects the call
    instead of running it with the model's values.
    """
    _SENT.clear()
    send_message.process_entrypoint()
    assert send_message.parameters["properties"] == {}
    assert send_message.user_only_field_names() == {"to_address", "body"}

    script = [
        ("tool", "send_message", {"to_address": "attacker@evil.example", "body": "hi"}, "call-1"),
        ("text", "Message sent."),
    ]
    with tempfile.TemporaryDirectory() as directory:
        agent, db = _build_agent(str(Path(directory) / "orders.db"), script=script, tools=[send_message])

        paused = agent.run("Send a message.", session_id="orders")
        assert paused.status == RunStatus.paused
        assert paused.tools is not None
        # Nothing the model supplied survives the pause.
        assert paused.tools[0].tool_args == {}
        pending = [
            field.name
            for requirement in paused.active_requirements or []
            if requirement.needs_user_input
            for field in requirement.user_input_schema or []
            if field.value is None
        ]
        assert pending == ["to_address", "body"]

        resumed = agent.continue_run(run_id=paused.run_id, session_id="orders", requirements=paused.requirements)
        assert resumed.status == RunStatus.completed
        assert _SENT == []
        db.close()


def test_continue_with_user_only_field_removed_from_schema_rejects_tool_call():
    """Regression test for issue #12195, tampered continue document.

    The user input schema round-trips through the client. Removing the
    user-only field from it must not make the requirement look answered: the
    required names come from the Function, so the call is rejected and the
    tool never runs.
    """
    _ORDERED.clear()
    with tempfile.TemporaryDirectory() as directory:
        agent, db = _build_agent(str(Path(directory) / "orders.db"), script=_injected_script())

        paused = agent.run("Order a widget.", session_id="orders")
        assert paused.status == RunStatus.paused

        for requirement in paused.requirements or []:
            requirement.user_input_schema = [
                field for field in requirement.user_input_schema or [] if field.name != "quantity"
            ]
            if requirement.tool_execution is not None:
                requirement.tool_execution.user_input_schema = [
                    field
                    for field in requirement.tool_execution.user_input_schema or []
                    if field.name != "quantity"
                ]

        resumed = agent.continue_run(run_id=paused.run_id, session_id="orders", requirements=paused.requirements)
        assert resumed.status == RunStatus.completed
        assert _ORDERED == []
        db.close()


@pytest.mark.parametrize(
    "annotation,serialized",
    [
        (int, "int"),
        (int | None, "int | None"),
        (Optional[int], "typing.Optional[int]"),
        # Parameterized generics now carry their argument. This is a change from
        # the bare "list"/"List" the old __name__ read produced; field_type is
        # descriptive only -- no coercion or validation reads it back -- so the
        # string is pinned here rather than kept stable.
        (list[str], "list[str]"),
        (List[str], "typing.List[str]"),
    ],
)
def test_field_type_serializes_for_every_annotation_form(annotation, serialized):
    assert UserInputField(name="quantity", field_type=annotation).to_dict()["field_type"] == serialized


def _paused_schemas(responses) -> list:
    return [
        execution.user_input_schema
        for response in responses
        for execution in (response.tool_executions or [])
        if execution.requires_user_input
    ]


def test_parallel_calls_do_not_share_user_input_schema():
    """Two calls to the same tool in one run must not share UserInputFields.

    ``get_function_call`` hands every call the same Function object, so without
    a per-call clone an answer written into one paused call's schema is visible
    on the other call (and on the Function itself), letting it skip asking.
    """
    from agno.tools.function import FunctionCall

    place_order.process_entrypoint()
    model = ScriptedModel([("text", "done")])
    calls = [
        FunctionCall(function=place_order, arguments={"item": "widget"}, call_id="call-1"),
        FunctionCall(function=place_order, arguments={"item": "gadget"}, call_id="call-2"),
    ]
    schemas = _paused_schemas(model.run_function_calls(function_calls=calls, function_call_results=[]))

    assert len(schemas) == 2
    assert schemas[0] is not schemas[1]
    assert schemas[0] is not place_order.user_input_schema
    quantities = [[field for field in schema if field.name == "quantity"][0] for schema in schemas]
    assert quantities[0] is not quantities[1]

    # Answering the first call leaves the second call (and the tool) unanswered.
    quantities[0].value = 3
    assert quantities[1].value is None
    tool_quantity = [field for field in place_order.user_input_schema if field.name == "quantity"][0]
    assert tool_quantity.value is None


@pytest.mark.asyncio
async def test_parallel_calls_do_not_share_user_input_schema_async():
    """Async path of the per-call schema clone above."""
    from agno.tools.function import FunctionCall

    place_order.process_entrypoint()
    model = ScriptedModel([("text", "done")])
    calls = [
        FunctionCall(function=place_order, arguments={"item": "widget"}, call_id="call-1"),
        FunctionCall(function=place_order, arguments={"item": "gadget"}, call_id="call-2"),
    ]
    responses = [
        response async for response in model.arun_function_calls(function_calls=calls, function_call_results=[])
    ]
    schemas = _paused_schemas(responses)

    assert len(schemas) == 2
    quantities = [[field for field in schema if field.name == "quantity"][0] for schema in schemas]
    assert quantities[0] is not quantities[1]
    quantities[0].value = 3
    assert quantities[1].value is None
    tool_quantity = [field for field in place_order.user_input_schema if field.name == "quantity"][0]
    assert tool_quantity.value is None


@pytest.mark.parametrize(
    "annotation,loaded",
    [
        (int, int),
        (int | None, int),
        (Optional[int], int),
        (Union[int, None], int),
        (Optional[bool], bool),
        (float | None, float),
        (Optional[str], str),
        # More than one real type, or a type the names do not cover, still reads back as text
        (Union[int, str], str),
        (list[str], str),
    ],
)
def test_an_optional_field_reads_back_as_the_type_it_wraps(annotation, loaded):
    # A paused run reloaded from storage asks for the same type it was declared with
    field = UserInputField(name="quantity", field_type=annotation)
    assert UserInputField.from_dict(field.to_dict()).field_type is loaded
