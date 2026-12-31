from unittest.mock import AsyncMock, Mock

import pytest

from agno.agent import RunEvent
from agno.os.interfaces.slack.events import process_event
from agno.os.interfaces.slack.state import StreamState
from agno.run.team import TeamRunEvent
from agno.run.workflow import WorkflowRunEvent


def _stream():
    s = AsyncMock()
    s.append = AsyncMock()
    return s


def _chunk(event, **kwargs):
    m = Mock(event=event)
    for k, v in kwargs.items():
        setattr(m, k, v)
    return m


def _tool_mock(tool_name="search", tool_call_id="call_1", tool_call_error=None, interrupted=None):
    t = Mock()
    t.tool_name = tool_name
    t.tool_call_id = tool_call_id
    t.tool_call_error = tool_call_error
    t.interrupted = interrupted
    return t


class TestReasoning:
    @pytest.mark.asyncio
    async def test_started_creates_card(self):
        state = StreamState()
        stream = _stream()
        await process_event(RunEvent.reasoning_started.value, _chunk(RunEvent.reasoning_started.value), state, stream)
        assert "reasoning_0" in state.task_cards
        assert state.task_cards["reasoning_0"].status == "in_progress"

    @pytest.mark.asyncio
    async def test_multiple_rounds_unique_keys(self):
        state = StreamState()
        stream = _stream()
        await process_event(RunEvent.reasoning_started.value, _chunk(RunEvent.reasoning_started.value), state, stream)
        await process_event(
            RunEvent.reasoning_completed.value, _chunk(RunEvent.reasoning_completed.value), state, stream
        )
        await process_event(RunEvent.reasoning_started.value, _chunk(RunEvent.reasoning_started.value), state, stream)
        assert "reasoning_0" in state.task_cards
        assert "reasoning_1" in state.task_cards


class TestToolLifecycle:
    @pytest.mark.asyncio
    async def test_started_creates_card(self):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(RunEvent.tool_call_started.value, tool=_tool_mock(), agent_name=None)
        await process_event(RunEvent.tool_call_started.value, chunk, state, stream)
        assert "call_1" in state.task_cards
        assert state.task_cards["call_1"].status == "in_progress"

    @pytest.mark.asyncio
    async def test_completed_success(self):
        state = StreamState()
        stream = _stream()
        state.track_task("call_1", "search")
        chunk = _chunk(RunEvent.tool_call_completed.value, tool=_tool_mock(), agent_name=None)
        await process_event(RunEvent.tool_call_completed.value, chunk, state, stream)
        assert state.task_cards["call_1"].status == "complete"

    @pytest.mark.asyncio
    async def test_completed_with_error(self):
        state = StreamState()
        stream = _stream()
        state.track_task("call_1", "search")
        tool = _tool_mock(tool_call_error="timeout")
        chunk = _chunk(RunEvent.tool_call_completed.value, tool=tool, agent_name=None)
        await process_event(RunEvent.tool_call_completed.value, chunk, state, stream)
        assert state.task_cards["call_1"].status == "error"

    @pytest.mark.asyncio
    async def test_tool_error_event(self):
        state = StreamState()
        stream = _stream()
        tool = _tool_mock(tool_call_id="call_err")
        chunk = _chunk(RunEvent.tool_call_error.value, tool=tool, agent_name=None, error="boom")
        await process_event(RunEvent.tool_call_error.value, chunk, state, stream)
        assert state.task_cards["call_err"].status == "error"
        assert state.error_count == 1

    @pytest.mark.asyncio
    async def test_tool_with_member_name(self):
        state = StreamState(entity_name="Main Agent")
        stream = _stream()
        chunk = _chunk(RunEvent.tool_call_started.value, tool=_tool_mock(), agent_name="Research Agent")
        await process_event(RunEvent.tool_call_started.value, chunk, state, stream)
        assert "research_agent_call_1" in state.task_cards


class TestContent:
    @pytest.mark.asyncio
    async def test_run_content_buffers(self):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(RunEvent.run_content.value, content="hello")
        await process_event(RunEvent.run_content.value, chunk, state, stream)
        assert state.text_buffer == "hello"

    @pytest.mark.asyncio
    async def test_answer_after_a_steer_opens_a_new_message_below_it(self):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(RunEvent.run_content.value, content="rivers and")
        await process_event(RunEvent.run_content.value, chunk, state, stream)
        chunk = _chunk(RunEvent.run_steered.value, interrupt=True)
        await process_event(RunEvent.run_steered.value, chunk, state, stream)
        # The text shown before the steer stays in the message above it
        stream.append.assert_awaited_with(markdown_text="rivers and")
        stream.continue_below.assert_awaited_once()
        chunk = _chunk(RunEvent.run_content.value, content="Mountains")
        await process_event(RunEvent.run_content.value, chunk, state, stream)
        assert state.text_buffer == "Mountains"

    @pytest.mark.asyncio
    async def test_steer_taken_at_a_tool_batch_also_opens_a_new_message(self):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(RunEvent.run_steered.value, interrupt=False)
        await process_event(RunEvent.run_steered.value, chunk, state, stream)
        stream.continue_below.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_intermediate_content_suppressed_for_team(self):
        state = StreamState(entity_type="team")
        stream = _stream()
        chunk = _chunk(RunEvent.run_intermediate_content.value, content="partial")
        await process_event(RunEvent.run_intermediate_content.value, chunk, state, stream)
        assert state.text_buffer == ""


class TestMemory:
    @pytest.mark.asyncio
    async def test_started_completed_lifecycle(self):
        state = StreamState()
        stream = _stream()
        await process_event(
            RunEvent.memory_update_started.value, _chunk(RunEvent.memory_update_started.value), state, stream
        )
        assert "memory_update" in state.task_cards
        assert state.task_cards["memory_update"].status == "in_progress"

        await process_event(
            RunEvent.memory_update_completed.value, _chunk(RunEvent.memory_update_completed.value), state, stream
        )
        assert state.task_cards["memory_update"].status == "complete"


class TestTerminalEvents:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "ev,expected", [(RunEvent.run_error.value, "error"), (RunEvent.run_cancelled.value, "cancelled")]
    )
    async def test_run_terminal_returns_true(self, ev, expected):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(ev, content="something went wrong")
        result = await process_event(ev, chunk, state, stream)
        assert result is True
        assert state.terminal_status == expected

    @pytest.mark.asyncio
    @pytest.mark.parametrize("ev,expected", [("WorkflowError", "error"), ("WorkflowCancelled", "cancelled")])
    async def test_workflow_terminal_returns_true(self, ev, expected):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(ev, error="wf failed", content=None)
        result = await process_event(ev, chunk, state, stream)
        assert result is True
        assert state.terminal_status == expected

    @pytest.mark.asyncio
    async def test_cancel_renders_stopped_not_error(self):
        state = StreamState()
        await process_event(RunEvent.run_cancelled.value, _chunk(RunEvent.run_cancelled.value), state, _stream())
        assert "_Stopped._" in state.text_buffer
        assert "Error" not in state.text_buffer


class TestTeamMemberEvents:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("ev", [RunEvent.run_error.value, RunEvent.run_cancelled.value])
    async def test_member_error_or_cancel_is_not_terminal(self, ev):
        state = StreamState(entity_type="team", entity_name="Team")
        chunk = _chunk(ev, content="member failed", team_id=None, parent_run_id=None)
        assert await process_event(ev, chunk, state, _stream()) is False
        assert state.terminal_status is None
        assert state.text_buffer == ""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("ev", [TeamRunEvent.run_error.value, TeamRunEvent.run_cancelled.value])
    async def test_nested_team_error_or_cancel_is_not_terminal(self, ev):
        state = StreamState(entity_type="team", entity_name="Team")
        chunk = _chunk(ev, content="sub-team failed", team_id="sub", parent_run_id="leader-run")
        assert await process_event(ev, chunk, state, _stream()) is False
        assert state.terminal_status is None

    @pytest.mark.asyncio
    async def test_member_cancel_then_team_cancel_only_leader_ends_reply(self):
        state = StreamState(entity_type="team", entity_name="Team")
        stream = _stream()
        member = _chunk(RunEvent.run_cancelled.value, team_id=None, parent_run_id=None)
        leader = _chunk(TeamRunEvent.run_cancelled.value, team_id="team-1", parent_run_id=None)
        assert await process_event(RunEvent.run_cancelled.value, member, state, stream) is False
        assert await process_event(TeamRunEvent.run_cancelled.value, leader, state, stream) is True
        assert state.terminal_status == "cancelled"

    @pytest.mark.asyncio
    async def test_nested_team_content_is_not_glued_to_the_leaders(self):
        state = StreamState(entity_type="team", entity_name="Team")
        stream = _stream()
        nested = _chunk(
            TeamRunEvent.run_content.value, content="inner answer", team_id="sub", parent_run_id="leader-run"
        )
        leader = _chunk(TeamRunEvent.run_content.value, content="outer answer", team_id="team-1", parent_run_id=None)
        await process_event(TeamRunEvent.run_content.value, nested, state, stream)
        await process_event(TeamRunEvent.run_content.value, leader, state, stream)
        assert state.text_buffer == "outer answer"

    @pytest.mark.asyncio
    async def test_leader_error_is_terminal(self):
        state = StreamState(entity_type="team", entity_name="Team")
        chunk = _chunk(TeamRunEvent.run_error.value, content="boom", team_id="team-1", parent_run_id=None)
        assert await process_event(TeamRunEvent.run_error.value, chunk, state, _stream()) is True
        assert state.terminal_status == "error"

    @pytest.mark.asyncio
    async def test_nested_team_pause_is_not_the_leaders(self):
        state = StreamState(entity_type="team", entity_name="Team")
        chunk = _chunk(TeamRunEvent.run_paused.value, team_id="sub", parent_run_id="leader-run")
        await process_event(TeamRunEvent.run_paused.value, chunk, state, _stream())
        assert state.paused_event is None

    @pytest.mark.asyncio
    async def test_leader_pause_reaches_the_pause_handler(self):
        state = StreamState(entity_type="team", entity_name="Team")
        chunk = _chunk(TeamRunEvent.run_paused.value, team_id="team-1", parent_run_id=None)
        await process_event(TeamRunEvent.run_paused.value, chunk, state, _stream())
        assert state.paused_event is chunk
        assert state.terminal_status == "paused"


class TestContentDedupe:
    @pytest.mark.asyncio
    async def test_output_model_draft_is_dropped(self):
        state = StreamState()
        stream = _stream()
        draft = _chunk(RunEvent.run_intermediate_content.value, content="draft answer")
        final = _chunk(RunEvent.run_content.value, content="final answer")
        await process_event(RunEvent.run_intermediate_content.value, draft, state, stream)
        await process_event(RunEvent.run_content.value, final, state, stream)
        completed = _chunk(RunEvent.run_completed.value, content="final answer")
        await process_event(RunEvent.run_completed.value, completed, state, stream)
        assert state.text_buffer == "final answer"

    @pytest.mark.asyncio
    async def test_draft_shown_when_no_final_content(self):
        state = StreamState()
        stream = _stream()
        draft = _chunk(RunEvent.run_intermediate_content.value, content="draft answer")
        await process_event(RunEvent.run_intermediate_content.value, draft, state, stream)
        await process_event(
            RunEvent.run_completed.value, _chunk(RunEvent.run_completed.value, content=None), state, stream
        )
        assert state.text_buffer == "draft answer"

    @pytest.mark.asyncio
    async def test_run_completed_content_shown_only_when_nothing_streamed(self):
        streamed = StreamState()
        stream = _stream()
        await process_event(
            RunEvent.run_content.value, _chunk(RunEvent.run_content.value, content="hi"), streamed, stream
        )
        streamed.flush()
        await process_event(
            RunEvent.run_completed.value, _chunk(RunEvent.run_completed.value, content="hi"), streamed, stream
        )
        assert streamed.text_buffer == ""

        silent = StreamState()
        await process_event(
            RunEvent.run_completed.value, _chunk(RunEvent.run_completed.value, content="hi"), silent, stream
        )
        assert silent.text_buffer == "hi"

    @pytest.mark.asyncio
    async def test_team_completed_content_shown_when_nothing_streamed(self):
        state = StreamState(entity_type="team", entity_name="Team")
        chunk = _chunk(TeamRunEvent.run_completed.value, content="team answer", team_id="team-1", parent_run_id=None)
        await process_event(TeamRunEvent.run_completed.value, chunk, state, _stream())
        assert state.text_buffer == "team answer"

    @pytest.mark.asyncio
    async def test_continuation_strips_paused_content(self):
        state = StreamState(paused_content="Let me check.")
        chunk = _chunk(RunEvent.run_completed.value, content="Let me check. Done.")
        await process_event(RunEvent.run_completed.value, chunk, state, _stream())
        assert state.text_buffer == "Done."


class TestTaskOutput:
    @pytest.mark.asyncio
    async def test_task_output_is_plain_string(self):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(RunEvent.tool_call_error.value, tool=_tool_mock(), agent_name=None, error="x" * 300)
        await process_event(RunEvent.tool_call_error.value, chunk, state, stream)
        sent = stream.append.call_args.kwargs["chunks"][0]
        assert sent["output"] == "x" * 200


class TestWorkflowPause:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("ev", ["WorkflowPaused", "StepPaused", "StepExecutorPaused"])
    async def test_workflow_pause_notice(self, ev):
        state = StreamState(entity_type="workflow")
        await process_event(ev, _chunk(ev), state, _stream())
        assert state.terminal_status == "workflow_paused"
        assert "Run paused — please resolve it in AgentOS" in state.text_buffer

    @pytest.mark.asyncio
    async def test_notice_shown_once(self):
        state = StreamState(entity_type="workflow")
        await process_event("StepPaused", _chunk("StepPaused"), state, _stream())
        await process_event("WorkflowPaused", _chunk("WorkflowPaused"), state, _stream())
        assert state.text_buffer.count("Run paused — please resolve it in AgentOS") == 1


class TestWorkflowSuppression:
    _SUPPRESSED = [
        RunEvent.run_content.value,
        RunEvent.reasoning_started.value,
        RunEvent.tool_call_started.value,
        RunEvent.tool_call_completed.value,
        RunEvent.tool_call_error.value,
        RunEvent.memory_update_started.value,
        RunEvent.memory_update_completed.value,
        RunEvent.run_intermediate_content.value,
        RunEvent.run_completed.value,
        RunEvent.run_error.value,
        RunEvent.run_cancelled.value,
    ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("ev", _SUPPRESSED)
    async def test_suppressed_in_workflow_mode(self, ev):
        state = StreamState(entity_type="workflow")
        stream = _stream()
        chunk = _chunk(ev, content="suppressed", tool=None)
        result = await process_event(ev, chunk, state, stream)
        assert result is False
        assert state.text_buffer == ""
        stream.append.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("ev", _SUPPRESSED)
    async def test_team_prefix_also_suppressed(self, ev):
        state = StreamState(entity_type="workflow")
        stream = _stream()
        team_ev = f"Team{ev}"
        chunk = _chunk(team_ev, content="suppressed", tool=None)
        result = await process_event(team_ev, chunk, state, stream)
        assert result is False
        assert state.text_buffer == ""


class TestWorkflowLifecycle:
    @pytest.mark.asyncio
    async def test_workflow_started(self):
        state = StreamState(entity_name="News Reporter")
        stream = _stream()
        chunk = _chunk(WorkflowRunEvent.workflow_started.value, workflow_name="News Reporter", run_id="run1")
        await process_event(WorkflowRunEvent.workflow_started.value, chunk, state, stream)
        assert "wf_run_run1" in state.task_cards

    @pytest.mark.asyncio
    async def test_workflow_completed_with_content(self):
        state = StreamState(entity_name="News Reporter")
        stream = _stream()
        chunk = _chunk(
            WorkflowRunEvent.workflow_completed.value,
            content="Final article",
            run_id="run1",
            workflow_name="News Reporter",
        )
        state.track_task("wf_run_run1", "Workflow: News Reporter")
        await process_event(WorkflowRunEvent.workflow_completed.value, chunk, state, stream)
        assert "Final article" in state.text_buffer
        assert state.task_cards["wf_run_run1"].status == "complete"

    @pytest.mark.asyncio
    async def test_workflow_completed_fallback_to_captured(self):
        state = StreamState()
        state.workflow_final_content = "captured output"
        stream = _stream()
        chunk = _chunk(WorkflowRunEvent.workflow_completed.value, content=None, run_id="run1", workflow_name="Test")
        await process_event(WorkflowRunEvent.workflow_completed.value, chunk, state, stream)
        assert "captured output" in state.text_buffer

    @pytest.mark.asyncio
    async def test_step_output_captures_in_workflow(self):
        state = StreamState(entity_type="workflow")
        stream = _stream()
        chunk = _chunk(WorkflowRunEvent.step_output.value, content="step result")
        await process_event(WorkflowRunEvent.step_output.value, chunk, state, stream)
        assert state.workflow_final_content == "step result"
        assert state.text_buffer == ""


class TestStructuralEvents:
    @pytest.mark.asyncio
    async def test_step_start_complete(self):
        state = StreamState()
        stream = _stream()
        await process_event(
            WorkflowRunEvent.step_started.value, Mock(step_name="research", step_id="s1"), state, stream
        )
        assert state.task_cards["wf_step_s1"].status == "in_progress"
        await process_event(
            WorkflowRunEvent.step_completed.value, Mock(step_name="research", step_id="s1"), state, stream
        )
        assert state.task_cards["wf_step_s1"].status == "complete"

    @pytest.mark.asyncio
    async def test_loop_full_lifecycle(self):
        state = StreamState()
        stream = _stream()
        await process_event(
            WorkflowRunEvent.loop_execution_started.value,
            Mock(step_name="retry", step_id="l1", max_iterations=3),
            state,
            stream,
        )
        assert "wf_loop_l1" in state.task_cards

        await process_event(
            WorkflowRunEvent.loop_iteration_started.value,
            Mock(step_name="retry", step_id="l1", iteration=1, max_iterations=3),
            state,
            stream,
        )
        assert "wf_loop_l1_iter_1" in state.task_cards

        await process_event(
            WorkflowRunEvent.loop_iteration_completed.value,
            Mock(step_name="retry", step_id="l1", iteration=1),
            state,
            stream,
        )
        assert state.task_cards["wf_loop_l1_iter_1"].status == "complete"

        await process_event(
            WorkflowRunEvent.loop_execution_completed.value, Mock(step_name="retry", step_id="l1"), state, stream
        )
        assert state.task_cards["wf_loop_l1"].status == "complete"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "started,completed,prefix",
        [
            (
                WorkflowRunEvent.parallel_execution_started,
                WorkflowRunEvent.parallel_execution_completed,
                "wf_parallel_",
            ),
            (WorkflowRunEvent.condition_execution_started, WorkflowRunEvent.condition_execution_completed, "wf_cond_"),
            (WorkflowRunEvent.router_execution_started, WorkflowRunEvent.router_execution_completed, "wf_router_"),
            (WorkflowRunEvent.steps_execution_started, WorkflowRunEvent.steps_execution_completed, "wf_steps_"),
        ],
    )
    async def test_structural_pairs(self, started, completed, prefix):
        state = StreamState()
        stream = _stream()
        await process_event(started.value, Mock(step_name="test", step_id="x1"), state, stream)
        assert state.task_cards[f"{prefix}x1"].status == "in_progress"
        await process_event(completed.value, Mock(step_name="test", step_id="x1"), state, stream)
        assert state.task_cards[f"{prefix}x1"].status == "complete"


class TestNormalization:
    @pytest.mark.asyncio
    async def test_team_events_normalized(self):
        state = StreamState()
        stream = _stream()
        chunk = _chunk(TeamRunEvent.run_content.value, content="team hello")
        await process_event(TeamRunEvent.run_content.value, chunk, state, stream)
        assert state.text_buffer == "team hello"

    @pytest.mark.asyncio
    async def test_unknown_event_returns_false(self):
        state = StreamState()
        stream = _stream()
        result = await process_event("CompletelyUnknownEvent", _chunk("CompletelyUnknownEvent"), state, stream)
        assert result is False
        stream.append.assert_not_called()
