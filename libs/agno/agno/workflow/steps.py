from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Iterator, List, Optional, Union
from uuid import uuid4

from agno.exceptions import RunCancelledException
from agno.media.storage.base import AsyncMediaStorage, MediaStorage
from agno.registry import Registry
from agno.run.agent import RunOutputEvent
from agno.run.base import RunContext
from agno.run.cancel import araise_if_cancelled, raise_if_cancelled
from agno.run.team import TeamRunOutputEvent
from agno.run.workflow import (
    StepsExecutionCompletedEvent,
    StepsExecutionStartedEvent,
    WorkflowRunOutput,
    WorkflowRunOutputEvent,
)
from agno.session.workflow import WorkflowSession
from agno.utils.log import log_debug, logger
from agno.workflow.step import Step, UnresolvableCallableError
from agno.workflow.types import HumanReview, OnReject, StepInput, StepOutput, StepRequirement, StepType
from agno.workflow.utils.hitl import (
    build_container_pause_context,
    restore_step_input,
    restore_step_outputs_dict,
    restore_step_outputs_list,
)

WorkflowSteps = List[
    Union[
        Callable[
            [StepInput], Union[StepOutput, Awaitable[StepOutput], Iterator[StepOutput], AsyncIterator[StepOutput]]
        ],
        Step,
        "Steps",  # type: ignore # noqa: F821
        "Loop",  # type: ignore # noqa: F821
        "Parallel",  # type: ignore # noqa: F821
        "Condition",  # type: ignore # noqa: F821
        "Router",  # type: ignore # noqa: F821
        "Workflow",  # type: ignore # noqa: F821 - Nested workflow support
    ]
]


@dataclass
class Steps:
    """A pipeline of steps that execute in order.

    HITL Mode:
        Pauses before executing the steps pipeline and asks the user to confirm:
        - User confirms -> execute all steps in the pipeline
        - User rejects -> skip the entire pipeline
    """

    # Steps to execute
    steps: WorkflowSteps

    # Pipeline identification
    name: Optional[str] = None
    description: Optional[str] = None

    human_review: HumanReview = field(default_factory=HumanReview)

    def __init__(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
        steps: Optional[List[Any]] = None,
        human_review: Optional[HumanReview] = None,
    ):
        self.name = name
        self.description = description
        self.steps = steps if steps else []

        self.human_review = human_review or HumanReview()

        from agno.workflow.types import validate_human_review_for_steps

        validate_human_review_for_steps(self.human_review)

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "type": "Steps",
            "name": self.name,
            "description": self.description,
            "steps": [step.to_dict() for step in self.steps if hasattr(step, "to_dict")],
        }
        if self.human_review:
            result["human_review"] = self.human_review.to_dict()
        return result

    def create_step_requirement(
        self,
        step_index: int,
        step_input: StepInput,
    ) -> StepRequirement:
        """Create a StepRequirement for HITL pause (confirmation).

        Args:
            step_index: Index of the steps pipeline in the workflow.
            step_input: The prepared input for the steps.

        Returns:
            StepRequirement configured for this steps pipeline's HITL needs.
        """
        on_reject = self.human_review.on_reject
        return StepRequirement(
            step_id=str(uuid4()),
            step_name=self.name or f"steps_{step_index + 1}",
            step_index=step_index,
            step_type="Steps",
            requires_confirmation=self.human_review.requires_confirmation,
            confirmation_message=self.human_review.confirmation_message
            or f"Execute steps pipeline '{self.name or 'steps'}'?",
            on_reject=on_reject.value if isinstance(on_reject, OnReject) else str(on_reject),
            requires_user_input=False,
            step_input=step_input,
        )

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        registry: Optional["Registry"] = None,
        db: Optional[Any] = None,
        links: Optional[List[Dict[str, Any]]] = None,
        strict: bool = False,
        branch_suffix: str = "",
    ) -> "Steps":
        from agno.workflow.condition import Condition
        from agno.workflow.loop import Loop
        from agno.workflow.parallel import Parallel
        from agno.workflow.router import Router

        def deserialize_step(step_data: Dict[str, Any], suffix: Optional[str] = None) -> Any:
            suffix = branch_suffix if suffix is None else suffix
            step_type = step_data.get("type", "Step")
            if step_type == "Loop":
                return Loop.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Parallel":
                return Parallel.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Steps":
                return cls.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Condition":
                return Condition.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Router":
                return Router.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            else:
                return Step.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )

        if data.get("human_review"):
            human_review = HumanReview.from_dict(data["human_review"])
        else:
            from agno.workflow.utils.hitl import drop_legacy_hitl_keys

            drop_legacy_hitl_keys(data, StepType.STEPS)
            human_review = HumanReview()

        return cls(
            name=data.get("name"),
            description=data.get("description"),
            steps=[deserialize_step(step) for step in data.get("steps", [])],
            human_review=human_review,
        )

    def _prepare_steps(self):
        """Prepare the steps for execution - mirrors workflow logic"""
        from agno.agent.agent import Agent
        from agno.agents.base import BaseExternalAgent
        from agno.team.team import Team
        from agno.workflow.condition import Condition
        from agno.workflow.loop import Loop
        from agno.workflow.parallel import Parallel
        from agno.workflow.router import Router
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        prepared_steps: WorkflowSteps = []
        for step in self.steps:
            if callable(step) and hasattr(step, "__name__"):
                prepared_steps.append(Step(name=step.__name__, description="User-defined callable step", executor=step))
            elif isinstance(step, (Agent, BaseExternalAgent)):
                prepared_steps.append(Step(name=step.name, description=step.description, agent=step))
            elif isinstance(step, Team):
                prepared_steps.append(Step(name=step.name, description=step.description, team=step))
            elif isinstance(step, Workflow):
                prepared_steps.append(Step(name=step.name, description=step.description, workflow=step))
            elif isinstance(step, (Step, Steps, Loop, Parallel, Condition, Router)):
                prepared_steps.append(step)
            else:
                raise ValueError(f"Invalid step type: {type(step).__name__}")

        self.steps = prepared_steps

    def _update_step_input_from_outputs(
        self,
        step_input: StepInput,
        step_outputs: Union[StepOutput, List[StepOutput]],
        steps_step_outputs: Optional[Dict[str, StepOutput]] = None,
    ) -> StepInput:
        """Helper to update step input from step outputs - mirrors Condition/Router logic"""
        current_images = step_input.images or []
        current_videos = step_input.videos or []
        current_audio = step_input.audio or []
        current_files = step_input.files or []

        if isinstance(step_outputs, list):
            step_images = sum([out.images or [] for out in step_outputs], [])
            step_videos = sum([out.videos or [] for out in step_outputs], [])
            step_audio = sum([out.audio or [] for out in step_outputs], [])
            step_files = sum([out.files or [] for out in step_outputs], [])
            # Use the last output's content for chaining
            previous_step_content = step_outputs[-1].content if step_outputs else None
        else:
            # Single output
            step_images = step_outputs.images or []
            step_videos = step_outputs.videos or []
            step_audio = step_outputs.audio or []
            step_files = step_outputs.files or []
            previous_step_content = step_outputs.content

        updated_previous_step_outputs = {}
        if step_input.previous_step_outputs:
            updated_previous_step_outputs.update(step_input.previous_step_outputs)
        if steps_step_outputs:
            updated_previous_step_outputs.update(steps_step_outputs)

        return StepInput(
            input=step_input.input,
            previous_step_content=previous_step_content,
            previous_step_outputs=updated_previous_step_outputs,
            additional_data=step_input.additional_data,
            images=current_images + step_images,
            videos=current_videos + step_videos,
            audio=current_audio + step_audio,
            files=current_files + step_files,
        )

    def _restore_pause_state(
        self,
        step_input: StepInput,
        resume_pause_context: Dict[str, Any],
    ) -> tuple:
        """Restore Steps execution state from a serialized pause context."""
        steps_id = resume_pause_context.get("container_step_id") or str(uuid4())
        all_results = restore_step_outputs_list(resume_pause_context.get("all_results"))
        steps_step_outputs = restore_step_outputs_dict(resume_pause_context.get("container_step_outputs"))
        current_step_input = restore_step_input(resume_pause_context.get("current_step_input"), step_input)
        resume_step_index = int(resume_pause_context.get("step_index", 0))
        child_context = resume_pause_context.get("child_context")
        return steps_id, all_results, current_step_input, steps_step_outputs, resume_step_index, child_context

    def _build_paused_step_output(
        self,
        steps_id: str,
        pause_step_index: int,
        current_step_input: StepInput,
        steps_step_outputs: Dict[str, StepOutput],
        prior_results: List[StepOutput],
        returned_steps: List[StepOutput],
        child_context: Optional[Dict[str, Any]],
    ) -> StepOutput:
        """Build a paused StepOutput carrying serialized Steps container state."""
        pause_context = build_container_pause_context(
            "steps",
            pause_step_index,
            steps_id,
            current_step_input,
            steps_step_outputs,
            child_context=child_context,
            all_results=prior_results,
        )
        return StepOutput(
            step_name=self.name,
            step_id=steps_id,
            step_type=StepType.STEPS,
            content=f"Steps {self.name} paused at inner step",
            steps=returned_steps,
            is_paused=True,
            pause_context=pause_context,
        )

    def execute(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> StepOutput:
        """Execute all steps in sequence and return the final result"""
        log_debug(f"Steps Start: {self.name} ({len(self.steps)} steps)", center=True, symbol="-")

        self._prepare_steps()

        if not self.steps:
            return StepOutput(step_name=self.name or "Steps", content="No steps to execute")

        # Track outputs and pass data between steps - following Condition/Router pattern
        if resume_pause_context is not None:
            (
                steps_id,
                all_results,
                current_step_input,
                steps_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            steps_id = str(uuid4())
            all_results = []
            current_step_input = step_input
            steps_step_outputs = {}
            resume_step_index = 0
            resume_child_context = None

        try:
            for i in range(resume_step_index, len(self.steps)):
                step = self.steps[i]
                if workflow_run_response and workflow_run_response.run_id:
                    raise_if_cancelled(workflow_run_response.run_id)
                step_name = getattr(step, "name", f"step_{i + 1}")
                log_debug(f"Steps {self.name}: Executing step {i + 1}/{len(self.steps)} - {step_name}")

                # Execute step
                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
                        step_output = step.execute(  # type: ignore
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            workflow_run_response=workflow_run_response,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            run_context=run_context,
                            session_state=session_state,
                            workflow_session=workflow_session,
                            add_workflow_history_to_steps=add_workflow_history_to_steps,
                            num_history_runs=num_history_runs,
                            background_tasks=background_tasks,
                            add_dependencies_to_context=add_dependencies_to_context,
                            add_session_state_to_context=add_session_state_to_context,
                            resume_pause_context=resume_child_context,
                            resumed_step_output=resumed_step_output,
                        )
                    else:
                        step_output = resumed_step_output if resumed_step_output is not None else StepOutput(content="")
                else:
                    step_output = step.execute(  # type: ignore
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        workflow_run_response=workflow_run_response,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        run_context=run_context,
                        session_state=session_state,
                        workflow_session=workflow_session,
                        add_workflow_history_to_steps=add_workflow_history_to_steps,
                        num_history_runs=num_history_runs,
                        background_tasks=background_tasks,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                    )

                # Handle both single StepOutput and List[StepOutput] (from Loop/Condition/Router steps)
                if isinstance(step_output, list):
                    # Check for executor HITL pause in list results
                    if step_output and getattr(step_output[-1], "is_paused", False):
                        prior_results = list(all_results)
                        all_results.extend(step_output)
                        return self._build_paused_step_output(
                            steps_id,
                            i,
                            current_step_input,
                            steps_step_outputs,
                            prior_results,
                            all_results,
                            getattr(step_output[-1], "pause_context", None),
                        )

                    all_results.extend(step_output)
                    if step_output:
                        steps_step_outputs[step_name] = step_output[-1]

                        if any(output.stop for output in step_output):
                            logger.info(f"Early termination requested by step {step_name}")
                            break
                else:
                    # Propagate executor HITL pause from inner step
                    if getattr(step_output, "is_paused", False):
                        prior_results = list(all_results)
                        all_results.append(step_output)
                        return self._build_paused_step_output(
                            steps_id,
                            i,
                            current_step_input,
                            steps_step_outputs,
                            prior_results,
                            all_results,
                            getattr(step_output, "pause_context", None),
                        )

                    all_results.append(step_output)
                    steps_step_outputs[step_name] = step_output

                    if step_output.stop:
                        logger.info(f"Early termination requested by step {step_name}")
                        break
                log_debug(f"Steps {self.name}: Step {step_name} completed successfully")

                # Update input for next step with proper chaining
                current_step_input = self._update_step_input_from_outputs(
                    current_step_input, step_output, steps_step_outputs
                )

            log_debug(f"Steps End: {self.name} ({len(all_results)} results)", center=True, symbol="-")

            return StepOutput(
                step_name=self.name,
                step_id=steps_id,
                step_type=StepType.STEPS,
                content=f"Steps {self.name} completed with {len(all_results)} results",
                success=all(result.success for result in all_results) if all_results else True,
                stop=any(result.stop for result in all_results) if all_results else False,
                steps=all_results,
            )

        except RunCancelledException:
            raise
        except UnresolvableCallableError:
            # A placeholder for an unresolved reference can never succeed:
            # converting it to a failed StepOutput would let the run complete.
            raise
        except Exception as e:
            logger.exception("Steps execution failed")
            return StepOutput(
                step_name=self.name or "Steps",
                content=f"Steps execution failed: {str(e)}",
                success=False,
                error=str(e),
            )

    def execute_stream(
        self,
        step_input: StepInput,
        workflow_run_response: WorkflowRunOutput,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        stream_events: bool = False,
        stream_executor_events: bool = True,
        step_index: Optional[Union[int, tuple]] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        parent_step_id: Optional[str] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> Iterator[Union[WorkflowRunOutputEvent, TeamRunOutputEvent, RunOutputEvent, StepOutput]]:
        """Execute all steps in sequence with streaming support"""
        log_debug(f"Steps Start: {self.name} ({len(self.steps)} steps)", center=True, symbol="-")

        self._prepare_steps()

        if resume_pause_context is not None:
            (
                steps_id,
                all_results,
                current_step_input,
                steps_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            steps_id = str(uuid4())
            if stream_events:
                # Yield steps execution started event
                yield StepsExecutionStartedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    steps_count=len(self.steps),
                    step_id=steps_id,
                    parent_step_id=parent_step_id,
                )

            if not self.steps:
                yield StepOutput(step_name=self.name or "Steps", content="No steps to execute")
                return

            all_results = []
            current_step_input = step_input
            steps_step_outputs = {}
            resume_step_index = 0
            resume_child_context = None

        try:
            for i in range(resume_step_index, len(self.steps)):
                step = self.steps[i]
                if workflow_run_response and workflow_run_response.run_id:
                    raise_if_cancelled(workflow_run_response.run_id)
                step_name = getattr(step, "name", f"step_{i + 1}")
                log_debug(f"Steps {self.name}: Executing step {i + 1}/{len(self.steps)} - {step_name}")

                step_outputs_for_step = []

                if step_index is None or isinstance(step_index, int):
                    # Steps is a main step - child steps get x.1, x.2, x.3 format
                    child_step_index = (step_index if step_index is not None else 1, i)  # Use i, not i+1
                else:
                    # Steps is already a child step - child steps get parent.1, parent.2, parent.3
                    child_step_index = step_index + (i,)  # Extend the tuple

                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
                        for event in step.execute_stream(  # type: ignore
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            run_context=run_context,
                            session_state=session_state,
                            stream_events=stream_events,
                            stream_executor_events=stream_executor_events,
                            workflow_run_response=workflow_run_response,
                            step_index=child_step_index,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            parent_step_id=steps_id,
                            workflow_session=workflow_session,
                            add_workflow_history_to_steps=add_workflow_history_to_steps,
                            num_history_runs=num_history_runs,
                            background_tasks=background_tasks,
                            add_dependencies_to_context=add_dependencies_to_context,
                            add_session_state_to_context=add_session_state_to_context,
                            resume_pause_context=resume_child_context,
                            resumed_step_output=resumed_step_output,
                        ):
                            if isinstance(event, StepOutput):
                                step_outputs_for_step.append(event)
                                all_results.append(event)
                            else:
                                yield event
                    elif resumed_step_output is not None:
                        step_outputs_for_step.append(resumed_step_output)
                        all_results.append(resumed_step_output)
                else:
                    # Stream step execution
                    for event in step.execute_stream(  # type: ignore
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        run_context=run_context,
                        session_state=session_state,
                        stream_events=stream_events,
                        stream_executor_events=stream_executor_events,
                        workflow_run_response=workflow_run_response,
                        step_index=child_step_index,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        parent_step_id=steps_id,
                        workflow_session=workflow_session,
                        add_workflow_history_to_steps=add_workflow_history_to_steps,
                        num_history_runs=num_history_runs,
                        background_tasks=background_tasks,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                    ):
                        if isinstance(event, StepOutput):
                            step_outputs_for_step.append(event)
                            all_results.append(event)
                        else:
                            # Yield other events (streaming content, step events, etc.)
                            yield event

                # Propagate executor HITL pause from inner step
                if step_outputs_for_step and getattr(step_outputs_for_step[-1], "is_paused", False):
                    prior_results = all_results[: len(all_results) - len(step_outputs_for_step)]
                    yield self._build_paused_step_output(
                        steps_id,
                        i,
                        current_step_input,
                        steps_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_outputs_for_step[-1], "pause_context", None),
                    )
                    return

                # Update step outputs tracking and prepare input for next step
                if step_outputs_for_step:
                    if len(step_outputs_for_step) == 1:
                        steps_step_outputs[step_name] = step_outputs_for_step[0]

                        if step_outputs_for_step[0].stop:
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step[0], steps_step_outputs
                        )
                    else:
                        # Use last output
                        steps_step_outputs[step_name] = step_outputs_for_step[-1]

                        if any(output.stop for output in step_outputs_for_step):
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step, steps_step_outputs
                        )

            log_debug(f"Steps End: {self.name} ({len(all_results)} results)", center=True, symbol="-")

            if stream_events:
                # Yield steps execution completed event
                yield StepsExecutionCompletedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    steps_count=len(self.steps),
                    executed_steps=len(all_results),
                    step_results=all_results,
                    step_id=steps_id,
                    parent_step_id=parent_step_id,
                )

            yield StepOutput(
                step_name=self.name,
                step_id=steps_id,
                step_type=StepType.STEPS,
                content=f"Steps {self.name} completed with {len(all_results)} results",
                success=all(result.success for result in all_results) if all_results else True,
                stop=any(result.stop for result in all_results) if all_results else False,
                steps=all_results,
            )

        except RunCancelledException:
            raise
        except UnresolvableCallableError:
            # A placeholder for an unresolved reference can never succeed:
            # converting it to a failed StepOutput would let the run complete.
            raise
        except Exception as e:
            logger.exception("Steps streaming failed")
            error_result = StepOutput(
                step_name=self.name or "Steps",
                content=f"Steps execution failed: {str(e)}",
                success=False,
                error=str(e),
            )
            yield error_result

    async def aexecute(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> StepOutput:
        """Execute all steps in sequence asynchronously and return the final result"""
        log_debug(f"Steps Start: {self.name} ({len(self.steps)} steps)", center=True, symbol="-")

        self._prepare_steps()

        if not self.steps:
            return StepOutput(step_name=self.name or "Steps", content="No steps to execute")

        # Track outputs and pass data between steps - following Condition/Router pattern
        if resume_pause_context is not None:
            (
                steps_id,
                all_results,
                current_step_input,
                steps_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            steps_id = str(uuid4())
            all_results = []
            current_step_input = step_input
            steps_step_outputs = {}
            resume_step_index = 0
            resume_child_context = None

        try:
            for i in range(resume_step_index, len(self.steps)):
                step = self.steps[i]
                if workflow_run_response and workflow_run_response.run_id:
                    await araise_if_cancelled(workflow_run_response.run_id)
                step_name = getattr(step, "name", f"step_{i + 1}")
                log_debug(f"Steps {self.name}: Executing async step {i + 1}/{len(self.steps)} - {step_name}")

                # Execute step
                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
                        step_output = await step.aexecute(  # type: ignore
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            workflow_run_response=workflow_run_response,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            run_context=run_context,
                            session_state=session_state,
                            workflow_session=workflow_session,
                            add_workflow_history_to_steps=add_workflow_history_to_steps,
                            num_history_runs=num_history_runs,
                            background_tasks=background_tasks,
                            add_dependencies_to_context=add_dependencies_to_context,
                            add_session_state_to_context=add_session_state_to_context,
                            resume_pause_context=resume_child_context,
                            resumed_step_output=resumed_step_output,
                        )
                    else:
                        step_output = resumed_step_output if resumed_step_output is not None else StepOutput(content="")
                else:
                    step_output = await step.aexecute(  # type: ignore
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        workflow_run_response=workflow_run_response,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        run_context=run_context,
                        session_state=session_state,
                        workflow_session=workflow_session,
                        add_workflow_history_to_steps=add_workflow_history_to_steps,
                        num_history_runs=num_history_runs,
                        background_tasks=background_tasks,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                    )

                # Handle both single StepOutput and List[StepOutput] (from Loop/Condition/Router steps)
                if isinstance(step_output, list):
                    # Check for executor HITL pause in list results
                    if step_output and getattr(step_output[-1], "is_paused", False):
                        prior_results = list(all_results)
                        all_results.extend(step_output)
                        return self._build_paused_step_output(
                            steps_id,
                            i,
                            current_step_input,
                            steps_step_outputs,
                            prior_results,
                            all_results,
                            getattr(step_output[-1], "pause_context", None),
                        )

                    all_results.extend(step_output)
                    if step_output:
                        steps_step_outputs[step_name] = step_output[-1]

                        if any(output.stop for output in step_output):
                            logger.info(f"Early termination requested by step {step_name}")
                            break
                else:
                    # Propagate executor HITL pause from inner step
                    if getattr(step_output, "is_paused", False):
                        prior_results = list(all_results)
                        all_results.append(step_output)
                        return self._build_paused_step_output(
                            steps_id,
                            i,
                            current_step_input,
                            steps_step_outputs,
                            prior_results,
                            all_results,
                            getattr(step_output, "pause_context", None),
                        )

                    all_results.append(step_output)
                    steps_step_outputs[step_name] = step_output

                    if step_output.stop:
                        logger.info(f"Early termination requested by step {step_name}")
                        break

                # Update input for next step with proper chaining
                current_step_input = self._update_step_input_from_outputs(
                    current_step_input, step_output, steps_step_outputs
                )

            log_debug(f"Steps End: {self.name} ({len(all_results)} results)", center=True, symbol="-")

            return StepOutput(
                step_name=self.name,
                step_id=steps_id,
                step_type=StepType.STEPS,
                content=f"Steps {self.name} completed with {len(all_results)} results",
                success=all(result.success for result in all_results) if all_results else True,
                stop=any(result.stop for result in all_results) if all_results else False,
                steps=all_results,
            )

        except RunCancelledException:
            raise
        except UnresolvableCallableError:
            # A placeholder for an unresolved reference can never succeed:
            # converting it to a failed StepOutput would let the run complete.
            raise
        except Exception as e:
            logger.exception("Async steps execution failed")
            return StepOutput(
                step_name=self.name or "Steps",
                content=f"Steps execution failed: {str(e)}",
                success=False,
                error=str(e),
            )

    async def aexecute_stream(
        self,
        step_input: StepInput,
        workflow_run_response: WorkflowRunOutput,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        stream_events: bool = False,
        stream_executor_events: bool = True,
        step_index: Optional[Union[int, tuple]] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        parent_step_id: Optional[str] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> AsyncIterator[Union[WorkflowRunOutputEvent, TeamRunOutputEvent, RunOutputEvent, StepOutput]]:
        """Execute all steps in sequence with async streaming support"""
        log_debug(f"Steps Start: {self.name} ({len(self.steps)} steps)", center=True, symbol="-")

        self._prepare_steps()

        if resume_pause_context is not None:
            (
                steps_id,
                all_results,
                current_step_input,
                steps_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            steps_id = str(uuid4())
            if stream_events:
                # Yield steps execution started event
                yield StepsExecutionStartedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    steps_count=len(self.steps),
                    step_id=steps_id,
                    parent_step_id=parent_step_id,
                )

            if not self.steps:
                yield StepOutput(step_name=self.name or "Steps", content="No steps to execute")
                return

            all_results = []
            current_step_input = step_input
            steps_step_outputs = {}
            resume_step_index = 0
            resume_child_context = None

        try:
            for i in range(resume_step_index, len(self.steps)):
                step = self.steps[i]
                if workflow_run_response and workflow_run_response.run_id:
                    await araise_if_cancelled(workflow_run_response.run_id)
                step_name = getattr(step, "name", f"step_{i + 1}")
                log_debug(f"Steps {self.name}: Executing async step {i + 1}/{len(self.steps)} - {step_name}")

                step_outputs_for_step = []

                if step_index is None or isinstance(step_index, int):
                    # Steps is a main step - child steps get x.1, x.2, x.3 format
                    child_step_index = (step_index if step_index is not None else 1, i)  # Use i, not i+1
                else:
                    # Steps is already a child step - child steps get parent.1, parent.2, parent.3
                    child_step_index = step_index + (i,)  # Extend the tuple

                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
                        async for event in step.aexecute_stream(  # type: ignore
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            run_context=run_context,
                            session_state=session_state,
                            stream_events=stream_events,
                            stream_executor_events=stream_executor_events,
                            workflow_run_response=workflow_run_response,
                            step_index=child_step_index,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            parent_step_id=steps_id,
                            workflow_session=workflow_session,
                            add_workflow_history_to_steps=add_workflow_history_to_steps,
                            num_history_runs=num_history_runs,
                            background_tasks=background_tasks,
                            add_dependencies_to_context=add_dependencies_to_context,
                            add_session_state_to_context=add_session_state_to_context,
                            resume_pause_context=resume_child_context,
                            resumed_step_output=resumed_step_output,
                        ):
                            if isinstance(event, StepOutput):
                                step_outputs_for_step.append(event)
                                all_results.append(event)
                            else:
                                yield event
                    elif resumed_step_output is not None:
                        step_outputs_for_step.append(resumed_step_output)
                        all_results.append(resumed_step_output)
                else:
                    # Stream step execution
                    async for event in step.aexecute_stream(  # type: ignore
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        run_context=run_context,
                        session_state=session_state,
                        stream_events=stream_events,
                        stream_executor_events=stream_executor_events,
                        workflow_run_response=workflow_run_response,
                        step_index=child_step_index,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        parent_step_id=steps_id,
                        workflow_session=workflow_session,
                        add_workflow_history_to_steps=add_workflow_history_to_steps,
                        num_history_runs=num_history_runs,
                        background_tasks=background_tasks,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                    ):
                        if isinstance(event, StepOutput):
                            step_outputs_for_step.append(event)
                            all_results.append(event)
                        else:
                            # Yield other events (streaming content, step events, etc.)
                            yield event

                # Propagate executor HITL pause from inner step
                if step_outputs_for_step and getattr(step_outputs_for_step[-1], "is_paused", False):
                    prior_results = all_results[: len(all_results) - len(step_outputs_for_step)]
                    yield self._build_paused_step_output(
                        steps_id,
                        i,
                        current_step_input,
                        steps_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_outputs_for_step[-1], "pause_context", None),
                    )
                    return

                # Update step outputs tracking and prepare input for next step
                if step_outputs_for_step:
                    if len(step_outputs_for_step) == 1:
                        steps_step_outputs[step_name] = step_outputs_for_step[0]

                        if step_outputs_for_step[0].stop:
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step[0], steps_step_outputs
                        )
                    else:
                        # Use last output
                        steps_step_outputs[step_name] = step_outputs_for_step[-1]

                        if any(output.stop for output in step_outputs_for_step):
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step, steps_step_outputs
                        )

            log_debug(f"Steps End: {self.name} ({len(all_results)} results)", center=True, symbol="-")
            # Yield steps execution completed event
            if stream_events:
                yield StepsExecutionCompletedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    steps_count=len(self.steps),
                    executed_steps=len(all_results),
                    step_results=all_results,
                    step_id=steps_id,
                    parent_step_id=parent_step_id,
                )

            yield StepOutput(
                step_name=self.name,
                step_id=steps_id,
                step_type=StepType.STEPS,
                content=f"Steps {self.name} completed with {len(all_results)} results",
                success=all(result.success for result in all_results) if all_results else True,
                stop=any(result.stop for result in all_results) if all_results else False,
                steps=all_results,
            )

        except RunCancelledException:
            raise
        except UnresolvableCallableError:
            # A placeholder for an unresolved reference can never succeed:
            # converting it to a failed StepOutput would let the run complete.
            raise
        except Exception as e:
            logger.exception("Async steps streaming failed")
            error_result = StepOutput(
                step_name=self.name or "Steps",
                content=f"Steps execution failed: {str(e)}",
                success=False,
                error=str(e),
            )
            yield error_result
