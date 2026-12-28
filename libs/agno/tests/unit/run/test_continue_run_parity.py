"""A continued run keeps what the run had: its schema, limit, media and followups, in every variant.

A continue that picks up a run that stopped mid-run is another attempt at that run, so its
pre-hooks run again. Each test stops a real Agent or Team run, by a model failure after its first
tool batch or by a pause, then continues it by run id through one of the four continue variants.
"""

import json
import uuid
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional

import pytest
from pydantic import BaseModel

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Image
from agno.models.base import Model
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.run import RunStatus
from agno.team.team import Team
from agno.tools import tool
from agno.tools.function import ToolResult

RUN_ID = "r1"
SESSION_ID = "s1"
MODES = ["sync", "sync_stream", "async", "async_stream"]
PLAN = [[("step_a", {})], [("step_b", {})]]


class _ScriptedModel(Model):
    """Calls the first batch of the plan that has a tool with no result in the transcript, then answers."""

    def __init__(self, plan: List[List[tuple]], fail_on_call: Optional[int] = None, final_content: str = "done"):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._plan = plan
        self.fail_on_call = fail_on_call
        self._final_content = final_content
        self.calls = 0
        self.response_formats: List[Any] = []

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        from agno.metrics import MessageMetrics

        self.calls += 1
        if self.calls == self.fail_on_call:
            raise RuntimeError("model unavailable")
        self.response_formats.append(kwargs.get("response_format"))
        messages = kwargs.get("messages") or (args[0] if args else [])
        done = [m.tool_name for m in messages if m.role == "tool"]
        response = ModelResponse(role="assistant")
        for batch in self._plan:
            if any(name not in done for name, _ in batch):
                response.tool_calls = [
                    {
                        "id": f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(call_args)},
                    }
                    for name, call_args in batch
                ]
                break
        else:
            response.content = self._final_content
            response.event = ModelResponseEvent.assistant_response.value
        response.response_usage = MessageMetrics(input_tokens=1, output_tokens=1, total_tokens=2)
        return response

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(args, kwargs)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(args, kwargs)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next(args, kwargs)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next(args, kwargs)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()


class _Scenario:
    """One component whose tools record what they were called with."""

    def __init__(self, component_type: str, plan: Optional[List[List[tuple]]] = None, **options: Any):
        self.tool_calls: List[str] = []
        self.dependencies_seen: List[Any] = []
        self.model = _ScriptedModel(plan or PLAN)
        common: Dict[str, Any] = dict(
            id="component-1",
            model=self.model,
            tools=self._tools(),
            db=InMemoryDb(),
            checkpoint="tool-batch",
            telemetry=False,
            **options,
        )
        self.component: Any
        if component_type == "team":
            member = Agent(id="member", name="Member", model=_ScriptedModel([]), telemetry=False)
            self.component = Team(members=[member], **common)
        else:
            self.component = Agent(**common)

    def _tools(self) -> List[Any]:
        @tool
        def step_a() -> str:
            """Step a."""
            self.tool_calls.append("step_a")
            return "a done"

        @tool
        def step_b(run_context: Any) -> str:
            """Step b."""
            self.tool_calls.append("step_b")
            self.dependencies_seen.append(run_context.dependencies)
            return "b done"

        @tool(requires_confirmation=True)
        def send_email() -> str:
            """Send an email."""
            self.tool_calls.append("send_email")
            return "email sent"

        @tool
        def make_chart() -> ToolResult:
            """Make a chart."""
            self.tool_calls.append("make_chart")
            return ToolResult(content="chart made", images=[Image(url="https://example.com/chart.png")])

        return [step_a, step_b, send_email, make_chart]

    def fail_after_first_batch(self) -> None:
        """Run until the model's second call, which fails: the run is stored as failed with one tool result."""
        self.model.fail_on_call = 2
        run = self.component.run("go", session_id=SESSION_ID, run_id=RUN_ID)
        self.model.fail_on_call = None
        assert run.status == RunStatus.error
        assert len(self.tool_calls) == 1

    async def run(self, mode: str) -> Any:
        target: Dict[str, Any] = dict(session_id=SESSION_ID, run_id=RUN_ID)
        if mode == "sync":
            self.component.run("go", **target)
        elif mode == "sync_stream":
            for _ in self.component.run("go", stream=True, **target):
                pass
        elif mode == "async":
            await self.component.arun("go", **target)
        else:
            async for _ in self.component.arun("go", stream=True, **target):
                pass
        return self.component.get_run_output(RUN_ID, SESSION_ID)

    async def continue_run(self, mode: str, **kwargs: Any) -> Any:
        target = dict(run_id=RUN_ID, session_id=SESSION_ID, **kwargs)
        if mode == "sync":
            self.component.continue_run(**target)
        elif mode == "sync_stream":
            for _ in self.component.continue_run(stream=True, **target):
                pass
        elif mode == "async":
            await self.component.acontinue_run(**target)
        else:
            async for _ in self.component.acontinue_run(stream=True, **target):
                pass
        return self.component.get_run_output(RUN_ID, SESSION_ID)


def _hook(calls: List[str]) -> Any:
    def set_tenant(run_context: Any) -> None:
        calls.append("pre_hook")
        run_context.dependencies = {**(run_context.dependencies or {}), "tenant": "acme"}

    return set_tenant


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_continue_of_a_failed_run_runs_the_pre_hooks_again(component_type: str, mode: str):
    hook_calls: List[str] = []
    scenario = _Scenario(component_type, pre_hooks=[_hook(hook_calls)])
    scenario.fail_after_first_batch()

    run = await scenario.continue_run(mode)

    assert run.status == RunStatus.completed
    assert hook_calls == ["pre_hook", "pre_hook"]
    assert scenario.dependencies_seen == [{"tenant": "acme"}]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_continue_of_a_paused_run_does_not_run_the_pre_hooks_again(component_type: str, mode: str):
    hook_calls: List[str] = []
    scenario = _Scenario(component_type, plan=[[("send_email", {})]], pre_hooks=[_hook(hook_calls)])
    paused = scenario.component.run("go", session_id=SESSION_ID, run_id=RUN_ID)
    assert paused.status == RunStatus.paused
    for requirement in paused.requirements:
        requirement.confirm()

    run = await scenario.continue_run(mode, requirements=paused.requirements)

    assert run.status == RunStatus.completed
    assert scenario.tool_calls == ["send_email"]
    assert hook_calls == ["pre_hook"]


class _Summary(BaseModel):
    company: str


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_continue_of_a_paused_run_keeps_the_output_schema_of_its_component(component_type: str, mode: str):
    scenario = _Scenario(component_type, plan=[[("send_email", {})]], output_schema=_Summary)
    scenario.model._final_content = json.dumps({"company": "Acme"})
    paused = scenario.component.run("go", session_id=SESSION_ID, run_id=RUN_ID)
    for requirement in paused.requirements:
        requirement.confirm()
    before_the_pause = list(scenario.model.response_formats)

    run = await scenario.continue_run(mode, requirements=paused.requirements)

    assert run.status == RunStatus.completed
    after_the_pause = scenario.model.response_formats[len(before_the_pause) :]
    assert before_the_pause[0] is not None
    assert {str(f) for f in after_the_pause} == {str(before_the_pause[0])}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_continue_of_a_failed_run_counts_the_tool_calls_it_kept_toward_the_limit(component_type: str, mode: str):
    scenario = _Scenario(component_type, tool_call_limit=1)
    scenario.fail_after_first_batch()

    run = await scenario.continue_run(mode)

    assert run.status == RunStatus.completed
    # step_a spent the limit before the run failed, so step_b is refused.
    assert scenario.tool_calls == ["step_a"]
    refused = [m for m in run.messages if m.role == "tool" and m.tool_name == "step_b"]
    assert len(refused) == 1 and refused[0].tool_call_error


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_follow_up_to_a_finished_run_has_its_own_tool_call_limit(component_type: str, mode: str):
    scenario = _Scenario(component_type, plan=[[("step_a", {})]], tool_call_limit=1)
    finished = scenario.component.run("go", session_id=SESSION_ID, run_id=RUN_ID)
    assert finished.status == RunStatus.completed
    assert scenario.tool_calls == ["step_a"]

    scenario.model._plan = [[("step_a", {})], [("step_b", {})], [("make_chart", {})]]
    await scenario.continue_run(mode, input="and then?")

    # The follow-up is a new run: step_a was the finished run's call, step_b spends the follow-up's limit.
    assert scenario.tool_calls == ["step_a", "step_b"]
    session = scenario.component.get_session(session_id=SESSION_ID)
    follow_up = next(run for run in session.runs if run.run_id != RUN_ID)
    assert follow_up.status == RunStatus.completed
    refused = [m for m in follow_up.messages if m.role == "tool" and m.tool_name == "make_chart"]
    assert len(refused) == 1 and refused[0].tool_call_error


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_continue_of_a_failed_run_suggests_followups(component_type: str, mode: str):
    followup_model = _ScriptedModel([], final_content=json.dumps({"suggestions": ["one", "two"]}))
    scenario = _Scenario(component_type, followups=True, followup_model=followup_model)
    scenario.fail_after_first_batch()

    run = await scenario.continue_run(mode)

    assert run.status == RunStatus.completed
    assert followup_model.calls == 1
    assert run.followups == ["one", "two"]


CHART_PLAN = [[("make_chart", {})], [("step_b", {})]]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_run_that_never_stops_stores_the_media_of_its_tools_once(component_type: str, mode: str):
    scenario = _Scenario(component_type, plan=CHART_PLAN)

    run = await scenario.run(mode)

    assert run.status == RunStatus.completed
    assert [image.url for image in run.images or []] == ["https://example.com/chart.png"]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_continue_of_a_failed_run_keeps_the_media_of_the_tools_it_kept(component_type: str, mode: str):
    scenario = _Scenario(component_type, plan=CHART_PLAN)
    scenario.fail_after_first_batch()

    run = await scenario.continue_run(mode)

    assert run.status == RunStatus.completed
    assert [image.url for image in run.images or []] == ["https://example.com/chart.png"]
