"""Integration and unit tests for Executor HITL resume inside Workflow containers.

Regression tests for agno-agi/agno#12089:
Resuming an executor HITL pause inside Condition, Loop, Steps, or Router must
resume the enclosing container so remaining sub-steps and remaining loop
iterations execute instead of being skipped.
"""

from typing import Any, List, Optional
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.message import Message
from agno.models.response import ToolExecution
from agno.run.agent import RunCompletedEvent, RunContentEvent, RunOutput, RunPausedEvent
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.run.workflow import StepExecutorContinuedEvent, StepExecutorPausedEvent, WorkflowRunOutput
from agno.workflow.condition import Condition
from agno.workflow.loop import Loop
from agno.workflow.router import Router
from agno.workflow.step import Step
from agno.workflow.steps import Steps
from agno.workflow.types import StepInput, StepOutput, StepRequirement
from agno.workflow.workflow import Workflow


class PausedExecutorAgent(Agent):
    """Lightweight deterministic Agent stub supporting pause-once or pause-N-times tool HITL."""

    def __init__(
        self,
        *,
        agent_id: str,
        name: str,
        pauses_before_complete: int = 1,
        final_prefix: str = "resolved",
        pause_on_calls: Optional[set[int]] = None,
    ) -> None:
        super().__init__(id=agent_id, name=name)
        self._pauses_before_complete = pauses_before_complete
        self._final_prefix = final_prefix
        self._pause_on_calls = pause_on_calls
        self._call_count = 0
        self._pause_counts_by_run: dict[str, int] = {}

    def _should_pause_this_call(self, call_idx: int) -> bool:
        if self._pause_on_calls is not None:
            return call_idx in self._pause_on_calls
        return self._pauses_before_complete > 0

    def _make_paused_output(self, run_id: str, session_id: Optional[str], call_idx: int) -> RunOutput:
        tool_exec = ToolExecution(
            tool_call_id=f"tc-{self.id}-{call_idx}",
            tool_name="confirm_action",
            requires_confirmation=True,
        )
        req = RunRequirement(
            tool_execution=tool_exec,
            id=f"req-{self.id}-{call_idx}",
        )
        out = RunOutput(
            run_id=run_id,
            agent_id=self.id,
            agent_name=self.name,
            session_id=session_id,
            content=f"{self.name} paused at call {call_idx}",
            status=RunStatus.paused,
            requirements=[req],
            messages=[Message(role="user", content=f"call {call_idx}")],
        )
        self._pause_counts_by_run[run_id] = 1
        return out

    def _make_completed_output(self, run_id: str, session_id: Optional[str], detail: str) -> RunOutput:
        return RunOutput(
            run_id=run_id,
            agent_id=self.id,
            agent_name=self.name,
            session_id=session_id,
            content=f"{self._final_prefix}:{detail}",
            status=RunStatus.completed,
        )

    def run(self, input: Any = None, **kwargs: Any) -> Any:
        self._call_count += 1
        call_idx = self._call_count
        run_id = kwargs.get("run_id") or str(uuid4())
        session_id = kwargs.get("session_id")
        stream = kwargs.get("stream", False)

        if self._should_pause_this_call(call_idx):
            paused = self._make_paused_output(run_id, session_id, call_idx)
            if stream:

                def _gen():
                    yield RunPausedEvent(
                        run_id=run_id,
                        agent_id=self.id,
                        agent_name=self.name,
                        session_id=session_id,
                        requirements=paused.requirements,
                    )
                    yield paused

                return _gen()
            return paused

        completed = self._make_completed_output(run_id, session_id, f"call={call_idx}|in={input}")
        if stream:

            def _gen_ok():
                yield RunContentEvent(content=str(completed.content))
                yield completed

            return _gen_ok()
        return completed

    def arun(self, input: Any = None, **kwargs: Any) -> Any:
        self._call_count += 1
        call_idx = self._call_count
        run_id = kwargs.get("run_id") or str(uuid4())
        session_id = kwargs.get("session_id")
        stream = kwargs.get("stream", False)

        if self._should_pause_this_call(call_idx):
            paused = self._make_paused_output(run_id, session_id, call_idx)
            if stream:

                async def _agen():
                    yield RunPausedEvent(
                        run_id=run_id,
                        agent_id=self.id,
                        agent_name=self.name,
                        session_id=session_id,
                        requirements=paused.requirements,
                    )
                    yield paused

                return _agen()

            async def _coro_paused():
                return paused

            return _coro_paused()

        completed = self._make_completed_output(run_id, session_id, f"call={call_idx}|in={input}")
        if stream:

            async def _agen_ok():
                yield RunContentEvent(content=str(completed.content))
                yield completed

            return _agen_ok()

        async def _coro_ok():
            return completed

        return _coro_ok()

    def _finish_or_chain_pause(self, run_response: RunOutput) -> RunOutput:
        run_id = run_response.run_id or str(uuid4())
        pauses_so_far = self._pause_counts_by_run.get(run_id, 1)
        if pauses_so_far < self._pauses_before_complete:
            tool_exec = ToolExecution(
                tool_call_id=f"tc-{self.id}-chain-{pauses_so_far + 1}",
                tool_name="confirm_action",
                requires_confirmation=True,
            )
            next_req = RunRequirement(
                tool_execution=tool_exec,
                id=f"req-{self.id}-chain-{pauses_so_far + 1}",
            )
            existing = list(run_response.requirements or [])
            out = RunOutput(
                run_id=run_id,
                agent_id=self.id,
                agent_name=self.name,
                session_id=run_response.session_id,
                content=f"{self.name} chained pause {pauses_so_far + 1}",
                status=RunStatus.paused,
                requirements=existing + [next_req],
                messages=run_response.messages,
            )
            self._pause_counts_by_run[run_id] = pauses_so_far + 1
            return out
        return self._make_completed_output(run_id, run_response.session_id, f"confirmed:{self.name}")

    def continue_run(self, run_response: Optional[RunOutput] = None, **kwargs: Any) -> Any:
        assert run_response is not None
        out = self._finish_or_chain_pause(run_response)
        if kwargs.get("stream", False):

            def _gen():
                if not out.is_paused:
                    yield RunContentEvent(content=str(out.content))
                    yield RunCompletedEvent(run_id=out.run_id, agent_id=self.id, content=out.content)
                else:
                    yield RunPausedEvent(
                        run_id=out.run_id,
                        agent_id=self.id,
                        agent_name=self.name,
                        session_id=out.session_id,
                        requirements=out.requirements,
                    )
                yield out

            return _gen()
        return out

    def acontinue_run(self, run_response: Optional[RunOutput] = None, **kwargs: Any) -> Any:
        assert run_response is not None
        out = self._finish_or_chain_pause(run_response)
        if kwargs.get("stream", False):

            async def _agen():
                if not out.is_paused:
                    yield RunContentEvent(content=str(out.content))
                    yield RunCompletedEvent(run_id=out.run_id, agent_id=self.id, content=out.content)
                else:
                    yield RunPausedEvent(
                        run_id=out.run_id,
                        agent_id=self.id,
                        agent_name=self.name,
                        session_id=out.session_id,
                        requirements=out.requirements,
                    )
                yield out

            return _agen()

        async def _coro_cont():
            return out

        return _coro_cont()


def _confirm_all_executor_reqs(run_output: WorkflowRunOutput) -> None:
    """Resolve every pending executor requirement in a paused WorkflowRunOutput."""
    for step_req in run_output.steps_requiring_executor_resolution:
        for req in step_req.executor_requirements or []:
            if isinstance(req, dict):
                req["confirmation"] = True
            else:
                req.confirm()


class TestStepRequirementPauseContextSerialization:
    """Serialization roundtrip for executor_pause_context on StepRequirement."""

    def test_executor_pause_context_roundtrip(self) -> None:
        ctx = {
            "container_type": "condition",
            "step_index": 0,
            "branch": "if",
            "all_results": [],
            "child_context": {"container_type": "loop", "iteration": 1, "step_index": 0},
        }
        req = StepRequirement(
            step_id="s1",
            step_name="cond",
            step_index=0,
            requires_executor_input=True,
            executor_requirements=[{"id": "r1"}],
            executor_id="a1",
            executor_name="Agent1",
            executor_run_id="run-1",
            executor_type="agent",
            executor_pause_context=ctx,
        )
        restored = StepRequirement.from_dict(req.to_dict())
        assert restored.executor_pause_context == ctx


class TestConditionExecutorHitlResume:
    """Tests that resuming executor HITL inside Condition runs all remaining sub-steps."""

    def _build_condition_workflow(self, tmp_path: Any, *, db_name: str, condition_result: bool = True):
        executed_log: List[str] = []
        agent = PausedExecutorAgent(agent_id="cond-agent", name="CondAgent")

        def after_hitl(step_input: StepInput) -> StepOutput:
            executed_log.append(f"after_hitl:{step_input.previous_step_content}")
            return StepOutput(step_name="after_hitl", content=f"after_hitl_ok({step_input.previous_step_content})")

        def else_after_hitl(step_input: StepInput) -> StepOutput:
            executed_log.append(f"else_after_hitl:{step_input.previous_step_content}")
            return StepOutput(
                step_name="else_after_hitl", content=f"else_after_hitl_ok({step_input.previous_step_content})"
            )

        def trailing_step(step_input: StepInput) -> StepOutput:
            executed_log.append(f"trailing:{step_input.previous_step_content}")
            return StepOutput(step_name="trailing", content=f"trailing_ok({step_input.previous_step_content})")

        wf = Workflow(
            name="condition_executor_hitl",
            db=SqliteDb(db_file=str(tmp_path / f"{db_name}.db")),
            steps=[
                Condition(
                    name="my_condition",
                    evaluator=lambda _: condition_result,
                    steps=[
                        Step(name="hitl_substep", agent=agent),
                        Step(name="after_hitl", executor=after_hitl),
                    ],
                    else_steps=[
                        Step(name="else_hitl_substep", agent=agent),
                        Step(name="else_after_hitl", executor=else_after_hitl),
                    ],
                ),
                Step(name="trailing", executor=trailing_step),
            ],
        )
        return wf, executed_log

    def test_condition_if_branch_resumes_remaining_substeps_sync(self, tmp_path: Any) -> None:
        wf, executed_log = self._build_condition_workflow(tmp_path, db_name="cond_if_sync", condition_result=True)
        run = wf.run("hello", session_id="s-cond-if-sync")
        assert run.status == RunStatus.paused
        assert executed_log == []

        _confirm_all_executor_reqs(run)
        resumed = wf.continue_run(run)

        assert resumed.status == RunStatus.completed
        assert executed_log == [
            "after_hitl:resolved:confirmed:CondAgent",
            "trailing:after_hitl_ok(resolved:confirmed:CondAgent)",
        ]
        assert resumed.step_results is not None
        assert len(resumed.step_results) == 2
        cond_out = resumed.step_results[0]
        assert [s.step_name for s in (cond_out.steps or [])] == ["hitl_substep", "after_hitl"]
        assert resumed.step_results[1].content == "trailing_ok(after_hitl_ok(resolved:confirmed:CondAgent))"

    def test_condition_else_branch_resumes_via_db_reload(self, tmp_path: Any) -> None:
        wf, executed_log = self._build_condition_workflow(tmp_path, db_name="cond_else_db", condition_result=False)
        paused = wf.run("hello", session_id="s-cond-else")
        assert paused.status == RunStatus.paused
        assert executed_log == []

        _confirm_all_executor_reqs(paused)
        # Continue using persisted run_id + session_id reload path
        resumed = wf.continue_run(
            run_id=paused.run_id,
            session_id=paused.session_id,
            step_requirements=paused.step_requirements,
        )

        assert resumed.status == RunStatus.completed
        assert executed_log == [
            "else_after_hitl:resolved:confirmed:CondAgent",
            "trailing:else_after_hitl_ok(resolved:confirmed:CondAgent)",
        ]
        assert [s.step_name for s in (resumed.step_results[0].steps or [])] == [
            "else_hitl_substep",
            "else_after_hitl",
        ]

    def test_condition_if_branch_resumes_remaining_substeps_stream(self, tmp_path: Any) -> None:
        wf, executed_log = self._build_condition_workflow(tmp_path, db_name="cond_if_stream", condition_result=True)
        events = list(wf.run("hello", session_id="s-cond-stream", stream=True, stream_events=True))
        assert any(isinstance(e, StepExecutorPausedEvent) for e in events)

        session = wf.get_session(session_id="s-cond-stream")
        paused_run = session.runs[-1]
        assert paused_run.is_paused
        _confirm_all_executor_reqs(paused_run)

        cont_events = list(wf.continue_run(paused_run, stream=True, stream_events=True))
        assert any(isinstance(e, StepExecutorContinuedEvent) for e in cont_events)

        resumed = wf.get_session(session_id="s-cond-stream").runs[-1]
        assert resumed.status == RunStatus.completed
        assert executed_log == [
            "after_hitl:resolved:confirmed:CondAgent",
            "trailing:after_hitl_ok(resolved:confirmed:CondAgent)",
        ]

    async def test_condition_if_branch_resumes_remaining_substeps_async(self, tmp_path: Any) -> None:
        wf, executed_log = self._build_condition_workflow(tmp_path, db_name="cond_if_async", condition_result=True)
        paused = await wf.arun("hello", session_id="s-cond-async")
        assert paused.status == RunStatus.paused

        _confirm_all_executor_reqs(paused)
        resumed = await wf.acontinue_run(paused)

        assert resumed.status == RunStatus.completed
        assert executed_log == [
            "after_hitl:resolved:confirmed:CondAgent",
            "trailing:after_hitl_ok(resolved:confirmed:CondAgent)",
        ]

    async def test_condition_if_branch_resumes_remaining_substeps_astream(self, tmp_path: Any) -> None:
        wf, executed_log = self._build_condition_workflow(tmp_path, db_name="cond_if_astream", condition_result=True)
        async for _ in wf.arun("hello", session_id="s-cond-astream", stream=True, stream_events=True):
            pass

        paused = wf.get_session(session_id="s-cond-astream").runs[-1]
        assert paused.is_paused
        _confirm_all_executor_reqs(paused)

        stream = await wf.acontinue_run(paused, stream=True, stream_events=True)
        cont_events = [e async for e in stream]
        assert any(isinstance(e, StepExecutorContinuedEvent) for e in cont_events)

        resumed = wf.get_session(session_id="s-cond-astream").runs[-1]
        assert resumed.status == RunStatus.completed
        assert executed_log == [
            "after_hitl:resolved:confirmed:CondAgent",
            "trailing:after_hitl_ok(resolved:confirmed:CondAgent)",
        ]

    def test_condition_multiple_pauses_and_chained_hitl(self, tmp_path: Any) -> None:
        agent1 = PausedExecutorAgent(agent_id="cond-a1", name="CondA1", pauses_before_complete=2)
        agent2 = PausedExecutorAgent(agent_id="cond-a2", name="CondA2", pauses_before_complete=1)
        log: List[str] = []

        wf = Workflow(
            name="condition_multi_pause",
            db=SqliteDb(db_file=str(tmp_path / "cond_multi.db")),
            steps=[
                Condition(
                    name="cond",
                    evaluator=lambda _: True,
                    steps=[
                        Step(name="step_0", agent=agent1),
                        Step(name="step_1", agent=agent2),
                        Step(
                            name="step_2",
                            executor=lambda si: (
                                log.append(f"s2:{si.previous_step_content}"),
                                StepOutput(content="done"),
                            )[1],
                        ),
                    ],
                )
            ],
        )

        # Pause 1: step_0 first HITL
        run = wf.run("go", session_id="s-multi")
        assert run.is_paused
        assert run.steps_requiring_executor_resolution[0].executor_id == "cond-a1"

        # Pause 2: step_0 chained HITL
        _confirm_all_executor_reqs(run)
        run = wf.continue_run(run)
        assert run.is_paused
        assert run.steps_requiring_executor_resolution[0].executor_id == "cond-a1"

        # Pause 3: step_1 HITL (now inside same Condition!)
        _confirm_all_executor_reqs(run)
        run = wf.continue_run(run)
        assert run.is_paused
        assert run.steps_requiring_executor_resolution[0].executor_id == "cond-a2"

        # Complete: step_1 finishes and step_2 runs
        _confirm_all_executor_reqs(run)
        run = wf.continue_run(run)
        assert run.status == RunStatus.completed
        assert log == ["s2:resolved:confirmed:CondA2"]
        assert [s.step_name for s in (run.step_results[0].steps or [])] == ["step_0", "step_1", "step_2"]


class TestLoopExecutorHitlResume:
    """Tests that resuming executor HITL inside Loop completes remaining sub-steps & iterations."""

    def _build_loop_workflow(
        self,
        tmp_path: Any,
        *,
        db_name: str,
        max_iterations: int = 3,
        pause_on_calls: Optional[set[int]] = None,
        forward_iteration_output: bool = True,
    ):
        log: List[str] = []
        agent = PausedExecutorAgent(
            agent_id="loop-agent",
            name="LoopAgent",
            pauses_before_complete=1 if pause_on_calls is None else 0,
            pause_on_calls=pause_on_calls if pause_on_calls is not None else {1},
        )

        def sub_step_two(step_input: StepInput) -> StepOutput:
            log.append(f"sub2:{step_input.previous_step_content}")
            return StepOutput(step_name="sub_2", content=f"sub2_out({step_input.previous_step_content})")

        def after_loop(step_input: StepInput) -> StepOutput:
            log.append(f"after_loop:{step_input.previous_step_content}")
            return StepOutput(step_name="after_loop", content=f"done({step_input.previous_step_content})")

        wf = Workflow(
            name="loop_executor_hitl",
            db=SqliteDb(db_file=str(tmp_path / f"{db_name}.db")),
            steps=[
                Loop(
                    name="my_loop",
                    max_iterations=max_iterations,
                    forward_iteration_output=forward_iteration_output,
                    steps=[
                        Step(name="sub_1", agent=agent),
                        Step(name="sub_2", executor=sub_step_two),
                    ],
                ),
                Step(name="after_loop", executor=after_loop),
            ],
        )
        return wf, log, agent

    def test_loop_resumes_remaining_substeps_and_iterations_sync(self, tmp_path: Any) -> None:
        # Pause in iteration 0 (call 1) and iteration 2 (call 3)
        wf, log, agent = self._build_loop_workflow(
            tmp_path, db_name="loop_sync", max_iterations=3, pause_on_calls={1, 3}
        )

        run = wf.run("start", session_id="s-loop-sync")
        assert run.is_paused
        assert agent._call_count == 1
        assert log == []

        _confirm_all_executor_reqs(run)
        run = wf.continue_run(run)
        # Iteration 0 finishes sub_2, iteration 1 runs both sub_1 & sub_2, iteration 2 pauses at sub_1 (call 3)
        assert run.is_paused
        assert agent._call_count == 3
        assert len(log) == 2

        _confirm_all_executor_reqs(run)
        run = wf.continue_run(run_id=run.run_id, session_id=run.session_id, step_requirements=run.step_requirements)

        assert run.status == RunStatus.completed
        assert agent._call_count == 3
        assert len(log) == 4  # 3x sub_2 + 1x after_loop
        assert log[-1].startswith("after_loop:")
        loop_out = run.step_results[0]
        assert len(loop_out.steps or []) == 6  # 3 iterations x 2 steps
        assert [s.step_name for s in (loop_out.steps or [])] == [
            "sub_1",
            "sub_2",
            "sub_1",
            "sub_2",
            "sub_1",
            "sub_2",
        ]

    def test_loop_forward_iteration_output_preserved_across_resume(self, tmp_path: Any) -> None:
        observed_prev_content: List[Any] = []
        observed_agent_inputs: List[Any] = []

        class RecordingAgent(PausedExecutorAgent):
            def run(self, input: Any = None, **kwargs: Any) -> Any:
                observed_agent_inputs.append(input)
                return super().run(input=input, **kwargs)

        agent = RecordingAgent(agent_id="loop-fwd", name="LoopFwd", pause_on_calls={1})

        def step_two(step_input: StepInput) -> StepOutput:
            content = step_input.get_step_content("s1")
            observed_prev_content.append(content)
            return StepOutput(step_name="s2", content=f"iter_val->{content}")

        wf = Workflow(
            name="loop_forward",
            db=SqliteDb(db_file=str(tmp_path / "loop_fwd.db")),
            steps=[
                Loop(
                    name="fwd_loop",
                    max_iterations=2,
                    forward_iteration_output=True,
                    steps=[
                        Step(name="s1", agent=agent),
                        Step(name="s2", executor=step_two),
                    ],
                )
            ],
        )

        paused = wf.run("seed", session_id="s-loop-fwd")
        assert paused.is_paused
        _confirm_all_executor_reqs(paused)
        done = wf.continue_run(paused)

        assert done.status == RunStatus.completed
        assert observed_prev_content[0] == "resolved:confirmed:LoopFwd"
        # Iteration 1's first step (s1) received Iteration 0's final output forwarded via forward_iteration_output=True
        assert observed_agent_inputs[1] == "iter_val->resolved:confirmed:LoopFwd"

    def test_loop_resumes_remaining_iterations_stream(self, tmp_path: Any) -> None:
        wf, log, agent = self._build_loop_workflow(
            tmp_path, db_name="loop_stream", max_iterations=3, pause_on_calls={1}
        )
        events = list(wf.run("start", session_id="s-loop-stream", stream=True, stream_events=True))
        assert any(isinstance(e, StepExecutorPausedEvent) for e in events)

        paused = wf.get_session(session_id="s-loop-stream").runs[-1]
        assert paused.is_paused
        _confirm_all_executor_reqs(paused)

        cont_events = list(wf.continue_run(paused, stream=True, stream_events=True))
        assert any(isinstance(e, StepExecutorContinuedEvent) for e in cont_events)

        resumed = wf.get_session(session_id="s-loop-stream").runs[-1]
        assert resumed.status == RunStatus.completed
        assert agent._call_count == 3
        assert len(log) == 4

    async def test_loop_resumes_remaining_iterations_async(self, tmp_path: Any) -> None:
        wf, log, agent = self._build_loop_workflow(tmp_path, db_name="loop_async", max_iterations=3, pause_on_calls={1})
        paused = await wf.arun("start", session_id="s-loop-async")
        assert paused.is_paused

        _confirm_all_executor_reqs(paused)
        resumed = await wf.acontinue_run(paused)

        assert resumed.status == RunStatus.completed
        assert agent._call_count == 3
        assert len(log) == 4

    async def test_loop_resumes_remaining_iterations_astream(self, tmp_path: Any) -> None:
        wf, log, agent = self._build_loop_workflow(
            tmp_path, db_name="loop_astream", max_iterations=3, pause_on_calls={1}
        )
        async for _ in wf.arun("start", session_id="s-loop-astream", stream=True, stream_events=True):
            pass

        paused = wf.get_session(session_id="s-loop-astream").runs[-1]
        assert paused.is_paused
        _confirm_all_executor_reqs(paused)

        stream = await wf.acontinue_run(paused, stream=True, stream_events=True)
        cont_events = [e async for e in stream]
        assert any(isinstance(e, StepExecutorContinuedEvent) for e in cont_events)

        resumed = wf.get_session(session_id="s-loop-astream").runs[-1]
        assert resumed.status == RunStatus.completed
        assert agent._call_count == 3
        assert len(log) == 4


class TestNestedAndOtherContainerExecutorHitlResume:
    """Tests nested Loop -> Condition -> Step and Steps / Router container HITL resume."""

    def test_nested_loop_containing_condition_hitl(self, tmp_path: Any) -> None:
        agent = PausedExecutorAgent(agent_id="nested-agent", name="NestedAgent", pause_on_calls={1})
        log: List[str] = []

        wf = Workflow(
            name="nested_loop_condition",
            db=SqliteDb(db_file=str(tmp_path / "nested.db")),
            steps=[
                Loop(
                    name="outer_loop",
                    max_iterations=2,
                    steps=[
                        Condition(
                            name="inner_cond",
                            evaluator=lambda _: True,
                            steps=[
                                Step(name="inner_hitl", agent=agent),
                                Step(
                                    name="inner_after",
                                    executor=lambda si: (log.append("inner_after"), StepOutput(content="c_done"))[1],
                                ),
                            ],
                        ),
                        Step(
                            name="loop_tail",
                            executor=lambda si: (log.append("loop_tail"), StepOutput(content="l_done"))[1],
                        ),
                    ],
                ),
                Step(
                    name="wf_tail",
                    executor=lambda si: (log.append("wf_tail"), StepOutput(content="wf_done"))[1],
                ),
            ],
        )

        paused = wf.run("go", session_id="s-nested")
        assert paused.is_paused
        assert log == []

        _confirm_all_executor_reqs(paused)
        resumed = wf.continue_run(paused)
        assert resumed.status == RunStatus.completed
        assert log == ["inner_after", "loop_tail", "inner_after", "loop_tail", "wf_tail"]

    def test_steps_and_router_containers_resume_remaining_substeps(self, tmp_path: Any) -> None:
        agent_s = PausedExecutorAgent(agent_id="steps-agent", name="StepsAgent", pause_on_calls={1})
        agent_r = PausedExecutorAgent(agent_id="router-agent", name="RouterAgent", pause_on_calls={1})
        log: List[str] = []

        step_a = Step(name="r_a", agent=agent_r)
        step_b = Step(name="r_b", executor=lambda _: (log.append("r_b"), StepOutput(content="rb_ok"))[1])

        wf = Workflow(
            name="steps_and_router_hitl",
            db=SqliteDb(db_file=str(tmp_path / "steps_router.db")),
            steps=[
                Steps(
                    name="group_steps",
                    steps=[
                        Step(name="s_hitl", agent=agent_s),
                        Step(
                            name="s_after", executor=lambda _: (log.append("s_after"), StepOutput(content="sa_ok"))[1]
                        ),
                    ],
                ),
                Router(
                    name="route_step",
                    selector=lambda _: [step_a, step_b],
                    choices=[step_a, step_b],
                ),
            ],
        )

        run = wf.run("go", session_id="s-sr")
        assert run.is_paused
        _confirm_all_executor_reqs(run)

        run = wf.continue_run(run)
        assert run.is_paused  # Now paused inside Router!
        assert log == ["s_after"]

        _confirm_all_executor_reqs(run)
        run = wf.continue_run(run)
        assert run.status == RunStatus.completed
        assert log == ["s_after", "r_b"]
