import inspect
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Iterator, List, Optional, Union
from uuid import uuid4

from agno.media.storage.base import AsyncMediaStorage, MediaStorage
from agno.registry import Registry
from agno.run.agent import RunOutputEvent
from agno.run.base import RunContext
from agno.run.cancel import araise_if_cancelled, raise_if_cancelled
from agno.run.team import TeamRunOutputEvent
from agno.run.workflow import (
    LoopExecutionCompletedEvent,
    LoopExecutionStartedEvent,
    LoopIterationCompletedEvent,
    LoopIterationStartedEvent,
    WorkflowRunOutput,
    WorkflowRunOutputEvent,
)
from agno.session.workflow import WorkflowSession
from agno.utils.log import log_debug, log_error, log_warning, logger
from agno.workflow.cel import CEL_AVAILABLE, evaluate_cel_loop_end_condition, is_cel_expression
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
class Loop:
    """A loop of steps that execute in order.

    The end_condition can be:
        - A callable function that takes List[StepOutput] and returns bool
        - A CEL (Common Expression Language) expression string
        - None (loop runs for max_iterations)

    CEL expressions for end_condition have access to:
        - current_iteration: Current iteration number (1-indexed, after completion)
        - max_iterations: Maximum iterations configured for the loop
        - all_success: Boolean - True if all steps in this iteration succeeded
        - last_step_content: Content string from the last step in the iteration
        - step_outputs: Map of step name to content string from the current iteration

    Example CEL expressions:
        - 'current_iteration >= 2'
        - 'current_iteration >= max_iterations'
        - 'all_success'
        - 'last_step_content.contains("DONE")'
        - 'all_success && current_iteration >= 2'

    HITL Mode:
        Start confirmation:
           - Pauses before the first iteration
           - User confirms -> execute loop, User rejects -> skip loop
    """

    steps: WorkflowSteps

    name: Optional[str] = None
    description: Optional[str] = None

    max_iterations: int = 3  # Default to 3
    end_condition: Optional[Union[Callable[[List[StepOutput]], bool], str]] = None

    # If True, the output of each iteration is forwarded as input to the next iteration.
    # When False (default), each iteration receives the original step input.
    forward_iteration_output: bool = False

    human_review: HumanReview = field(default_factory=HumanReview)

    def __init__(
        self,
        steps: WorkflowSteps,
        name: Optional[str] = None,
        description: Optional[str] = None,
        max_iterations: int = 3,
        end_condition: Optional[Union[Callable[[List[StepOutput]], bool], str]] = None,
        forward_iteration_output: bool = False,
        human_review: Optional[HumanReview] = None,
    ):
        self.steps = steps
        self.name = name
        self.description = description
        self.max_iterations = max_iterations
        self.end_condition = end_condition
        self.forward_iteration_output = forward_iteration_output

        self.human_review = human_review or HumanReview()

        from agno.workflow.types import validate_human_review_for_loop

        validate_human_review_for_loop(self.human_review)

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "type": "Loop",
            "name": self.name,
            "description": self.description,
            "steps": [step.to_dict() for step in self.steps if hasattr(step, "to_dict")],
            "max_iterations": self.max_iterations,
        }
        # Serialize end_condition
        if self.end_condition is None:
            result["end_condition"] = None
            result["end_condition_type"] = None
        elif isinstance(self.end_condition, str):
            result["end_condition"] = self.end_condition
            result["end_condition_type"] = "cel"
        elif callable(self.end_condition):
            result["end_condition"] = self.end_condition.__name__
            result["end_condition_type"] = "function"
        else:
            raise ValueError(f"Invalid end_condition type: {type(self.end_condition).__name__}")

        result["forward_iteration_output"] = self.forward_iteration_output

        # Add HITL config
        result["human_review"] = self.human_review.to_dict()

        return result

    def create_step_requirement(
        self,
        step_index: int,
        step_input: StepInput,
    ) -> StepRequirement:
        """Create a StepRequirement for HITL pause.

        Args:
            step_index: Index of the loop in the workflow.
            step_input: The prepared input for the loop.

        Returns:
            StepRequirement configured for this loop's HITL needs.
        """
        message = self.human_review.confirmation_message or f"Execute loop '{self.name or 'loop'}'?"

        on_reject = self.human_review.on_reject
        return StepRequirement(
            step_id=str(uuid4()),
            step_name=self.name or f"loop_{step_index + 1}",
            step_index=step_index,
            step_type="Loop",
            requires_confirmation=True,
            confirmation_message=message,
            on_reject=on_reject.value if isinstance(on_reject, OnReject) else str(on_reject),
            requires_user_input=False,
            step_input=step_input,
        )

    def create_iteration_review_requirement(
        self,
        step_index: int,
        iteration: int,
        step_input: StepInput,
        iteration_output: StepOutput,
    ) -> StepRequirement:
        """Create a StepRequirement for per-iteration review.

        Args:
            step_index: Index of the loop in the workflow.
            iteration: The iteration number that just completed (0-based).
            step_input: The input used for the iteration.
            iteration_output: The output from the completed iteration.

        Returns:
            StepRequirement configured for iteration review.
        """
        message = self.human_review.iteration_review_message or (
            f"Loop '{self.name or 'loop'}' completed iteration {iteration + 1}/{self.max_iterations}. Continue?"
        )

        on_reject = self.human_review.on_reject
        return StepRequirement(
            step_id=str(uuid4()),
            step_name=self.name or f"loop_{step_index + 1}",
            step_index=step_index,
            step_type="Loop",
            requires_output_review=True,
            output_review_message=message,
            requires_confirmation=True,
            confirmation_message=message,
            on_reject=on_reject.value if isinstance(on_reject, OnReject) else str(on_reject),
            step_input=step_input,
            step_output=iteration_output,
            is_post_execution=True,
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
    ) -> "Loop":
        from agno.workflow.condition import Condition
        from agno.workflow.parallel import Parallel
        from agno.workflow.router import Router
        from agno.workflow.steps import Steps

        def deserialize_step(step_data: Dict[str, Any], suffix: Optional[str] = None) -> Any:
            suffix = branch_suffix if suffix is None else suffix
            step_type = step_data.get("type", "Step")
            if step_type == "Loop":
                return cls.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Parallel":
                return Parallel.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Steps":
                return Steps.from_dict(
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

        # Deserialize end_condition
        end_condition_data = data.get("end_condition")
        end_condition_type = data.get("end_condition_type")
        end_condition: Optional[Union[Callable[[List[StepOutput]], bool], str]] = None

        if end_condition_data is None:
            end_condition = None
        elif isinstance(end_condition_data, str):
            if end_condition_type == "cel" or (end_condition_type is None and is_cel_expression(end_condition_data)):
                end_condition = end_condition_data
            else:
                end_condition = registry.get_function(end_condition_data) if registry else None
                if end_condition is None:
                    if registry:
                        message = f"End condition function '{end_condition_data}' not found in registry"
                    else:
                        message = f"Registry required to deserialize end_condition function '{end_condition_data}'"
                    if strict:
                        from agno.exceptions import ComponentRehydrationError

                        raise ComponentRehydrationError(message)
                    from agno.workflow.step import _unresolvable_callable_placeholder

                    log_warning(message)
                    end_condition = _unresolvable_callable_placeholder("Loop end condition", end_condition_data)

        if data.get("human_review"):
            human_review = HumanReview.from_dict(data["human_review"])
        else:
            from agno.workflow.utils.hitl import drop_legacy_hitl_keys

            drop_legacy_hitl_keys(data, StepType.LOOP)
            human_review = HumanReview()

        return cls(
            name=data.get("name"),
            description=data.get("description"),
            steps=[deserialize_step(step) for step in data.get("steps", [])],
            max_iterations=data.get("max_iterations", 3),
            end_condition=end_condition,
            forward_iteration_output=data.get("forward_iteration_output", False),
            human_review=human_review,
        )

    def _evaluate_end_condition(self, iteration_results: List[StepOutput], current_iteration: int = 0) -> bool:
        """Evaluate the end condition and return whether the loop should stop."""
        if self.end_condition is None:
            return False

        if isinstance(self.end_condition, str):
            if not CEL_AVAILABLE:
                log_error("CEL expression used but cel-python is not installed. Install with: pip install cel-python")
                return False
            try:
                return evaluate_cel_loop_end_condition(
                    self.end_condition, iteration_results, current_iteration, self.max_iterations
                )
            except Exception as e:
                log_warning(f"CEL end condition evaluation failed: {str(e)}")
                return False

        if callable(self.end_condition):
            try:
                return self.end_condition(iteration_results)
            except UnresolvableCallableError:
                raise
            except Exception as e:
                log_warning(f"End condition evaluation failed: {str(e)}")
                return False

        return False

    async def _aevaluate_end_condition(self, iteration_results: List[StepOutput], current_iteration: int = 0) -> bool:
        """Async evaluate the end condition."""
        if self.end_condition is None:
            return False

        if isinstance(self.end_condition, str):
            if not CEL_AVAILABLE:
                log_error("CEL expression used but cel-python is not installed. Install with: pip install cel-python")
                return False
            try:
                return evaluate_cel_loop_end_condition(
                    self.end_condition, iteration_results, current_iteration, self.max_iterations
                )
            except Exception as e:
                log_warning(f"CEL end condition evaluation failed: {str(e)}")
                return False

        if callable(self.end_condition):
            try:
                if inspect.iscoroutinefunction(self.end_condition):
                    return await self.end_condition(iteration_results)
                else:
                    return self.end_condition(iteration_results)
            except UnresolvableCallableError:
                raise
            except Exception as e:
                log_warning(f"End condition evaluation failed: {str(e)}")
                return False

        return False

    def _prepare_steps(self):
        """Prepare the steps for execution - mirrors workflow logic"""
        from agno.agent.agent import Agent
        from agno.agents.base import BaseExternalAgent
        from agno.team.team import Team
        from agno.workflow.condition import Condition
        from agno.workflow.parallel import Parallel
        from agno.workflow.router import Router
        from agno.workflow.step import Step
        from agno.workflow.steps import Steps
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
        loop_step_outputs: Optional[Dict[str, StepOutput]] = None,
    ) -> StepInput:
        """Helper to update step input from step outputs (handles both single and multiple outputs)"""
        current_images = step_input.images or []
        current_videos = step_input.videos or []
        current_audio = step_input.audio or []
        current_files = step_input.files or []

        if isinstance(step_outputs, list):
            all_images = sum([out.images or [] for out in step_outputs], [])
            all_videos = sum([out.videos or [] for out in step_outputs], [])
            all_audio = sum([out.audio or [] for out in step_outputs], [])
            all_files = sum([out.files or [] for out in step_outputs], [])

            # Use the last output's content for chaining
            previous_step_content = step_outputs[-1].content if step_outputs else None
        else:
            # Single output
            all_images = step_outputs.images or []
            all_videos = step_outputs.videos or []
            all_audio = step_outputs.audio or []
            all_files = step_outputs.files or []
            previous_step_content = step_outputs.content

        updated_previous_step_outputs = {}
        if step_input.previous_step_outputs:
            updated_previous_step_outputs.update(step_input.previous_step_outputs)
        if loop_step_outputs:
            updated_previous_step_outputs.update(loop_step_outputs)

        return StepInput(
            input=step_input.input,
            previous_step_content=previous_step_content,
            previous_step_outputs=updated_previous_step_outputs,
            additional_data=step_input.additional_data,
            images=current_images + all_images,
            videos=current_videos + all_videos,
            audio=current_audio + all_audio,
            files=current_files + all_files,
        )

    def _restore_pause_state(
        self,
        step_input: StepInput,
        resume_pause_context: Dict[str, Any],
    ) -> tuple:
        """Restore Loop execution state from a serialized pause context."""
        loop_step_id = resume_pause_context.get("container_step_id") or str(uuid4())
        raw_prev = resume_pause_context.get("previous_iteration_results") or []
        all_results: List[List[StepOutput]] = [restore_step_outputs_list(ir) for ir in raw_prev]
        iteration = int(resume_pause_context.get("iteration", 0))
        resume_step_index = int(resume_pause_context.get("step_index", 0))
        iteration_step_input = restore_step_input(resume_pause_context.get("iteration_step_input"), step_input)
        resumed_iteration_results = restore_step_outputs_list(resume_pause_context.get("iteration_results"))
        resumed_loop_step_outputs = restore_step_outputs_dict(resume_pause_context.get("container_step_outputs"))
        resumed_current_step_input = restore_step_input(
            resume_pause_context.get("current_step_input"), iteration_step_input
        )
        resume_child_context = resume_pause_context.get("child_context")
        return (
            loop_step_id,
            all_results,
            iteration,
            iteration_step_input,
            resume_step_index,
            resumed_iteration_results,
            resumed_loop_step_outputs,
            resumed_current_step_input,
            resume_child_context,
        )

    def _build_paused_step_output(
        self,
        loop_step_id: str,
        iteration: int,
        pause_step_index: int,
        iteration_step_input: StepInput,
        current_step_input: StepInput,
        loop_step_outputs: Dict[str, StepOutput],
        previous_iteration_results: List[List[StepOutput]],
        prior_iteration_results: List[StepOutput],
        paused_step_outputs: List[StepOutput],
        child_context: Optional[Dict[str, Any]],
    ) -> StepOutput:
        """Build a paused StepOutput carrying serialized Loop container state."""
        pause_context = build_container_pause_context(
            "loop",
            pause_step_index,
            loop_step_id,
            current_step_input,
            loop_step_outputs,
            child_context=child_context,
            iteration=iteration,
            previous_iteration_results=previous_iteration_results,
            iteration_results=prior_iteration_results,
            iteration_step_input=iteration_step_input,
        )
        flattened: List[StepOutput] = []
        for ir in previous_iteration_results:
            flattened.extend(ir)
        flattened.extend(prior_iteration_results)
        flattened.extend(paused_step_outputs)
        return StepOutput(
            step_name=self.name,
            step_id=loop_step_id,
            step_type=StepType.LOOP,
            content=f"Loop {self.name} paused at inner step",
            steps=flattened,
            is_paused=True,
            pause_context=pause_context,
        )

    def execute(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_from_iteration: int = 0,
        previous_iteration_results: Optional[List[List[StepOutput]]] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> StepOutput:
        """Execute loop steps with iteration control - mirrors workflow execution logic

        Args:
            resume_from_iteration: Skip iterations before this number (used when
                resuming after a per-iteration review pause).
            previous_iteration_results: Results from already-completed iterations
                (used when resuming to preserve previous work).
        """
        # Use workflow logger for loop orchestration
        log_debug(f"Loop Start: {self.name}", center=True, symbol="=")

        # Prepare steps first
        self._prepare_steps()

        resume_step_index: Optional[int] = None
        resumed_iteration_results: List[StepOutput] = []
        resumed_loop_step_outputs: Dict[str, StepOutput] = {}
        resumed_current_step_input = step_input
        resume_child_context: Optional[Dict[str, Any]] = None

        if resume_pause_context is not None:
            (
                loop_step_id,
                all_results,
                iteration,
                step_input,
                resume_step_index,
                resumed_iteration_results,
                resumed_loop_step_outputs,
                resumed_current_step_input,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            loop_step_id = str(uuid4())
            all_results = list(previous_iteration_results) if previous_iteration_results else []
            iteration = resume_from_iteration
        early_termination = False

        while iteration < self.max_iterations:
            if workflow_run_response and workflow_run_response.run_id:
                raise_if_cancelled(workflow_run_response.run_id)
            # Execute all steps in this iteration - mirroring workflow logic
            is_resuming_iteration = resume_step_index is not None
            if is_resuming_iteration and resume_step_index is not None:
                start_inner_idx = resume_step_index
                iteration_results = resumed_iteration_results
                current_step_input = resumed_current_step_input
                loop_step_outputs = resumed_loop_step_outputs
                active_child_context = resume_child_context
                resume_step_index = None
                resume_child_context = None
            else:
                start_inner_idx = 0
                iteration_results = []
                current_step_input = step_input
                loop_step_outputs = {}  # Track outputs within this loop iteration
                active_child_context = None

            for i in range(start_inner_idx, len(self.steps)):
                step = self.steps[i]
                if is_resuming_iteration and i == start_inner_idx:
                    if active_child_context is not None:
                        step_output = step.execute(  # type: ignore[union-attr]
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
                            resume_pause_context=active_child_context,
                            resumed_step_output=resumed_step_output,
                        )
                    else:
                        step_output = resumed_step_output if resumed_step_output is not None else StepOutput(content="")
                else:
                    step_output = step.execute(  # type: ignore[union-attr]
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

                # Check if inner step is paused (HITL propagation)
                if isinstance(step_output, list):
                    if step_output and getattr(step_output[-1], "is_paused", False):
                        return self._build_paused_step_output(
                            loop_step_id,
                            iteration,
                            i,
                            step_input,
                            current_step_input,
                            loop_step_outputs,
                            all_results,
                            iteration_results,
                            step_output,
                            getattr(step_output[-1], "pause_context", None),
                        )
                elif getattr(step_output, "is_paused", False):
                    return self._build_paused_step_output(
                        loop_step_id,
                        iteration,
                        i,
                        step_input,
                        current_step_input,
                        loop_step_outputs,
                        all_results,
                        iteration_results,
                        [step_output],
                        getattr(step_output, "pause_context", None),
                    )

                # Handle both single StepOutput and List[StepOutput] (from Loop/Condition steps)
                if isinstance(step_output, list):
                    # This is a step that returns multiple outputs (Loop, Condition etc.)
                    iteration_results.extend(step_output)
                    if step_output:  # Add last output to loop tracking
                        step_name = getattr(step, "name", f"step_{i + 1}")
                        loop_step_outputs[step_name] = step_output[-1]

                        if any(output.stop for output in step_output):
                            logger.info(f"Early termination requested by step {step_name}")
                            early_termination = True
                            break
                else:
                    # Single StepOutput
                    iteration_results.append(step_output)
                    step_name = getattr(step, "name", f"step_{i + 1}")
                    loop_step_outputs[step_name] = step_output

                    if step_output.stop:
                        logger.info(f"Early termination requested by step {step_name}")
                        early_termination = True
                        break

                # Update step input for next step
                current_step_input = self._update_step_input_from_outputs(
                    current_step_input, step_output, loop_step_outputs
                )

            all_results.append(iteration_results)
            iteration += 1

            # Check end condition
            if self._evaluate_end_condition(iteration_results, iteration):
                break

            # Break out of iteration loop if early termination was requested
            if early_termination:
                log_debug(f"Loop ending early due to step termination request at iteration {iteration}")
                break

            # Per-iteration review: pause for human review before continuing
            if self.human_review.requires_iteration_review and iteration < self.max_iterations:
                # Build the last iteration output for review
                last_iter_output = iteration_results[-1] if iteration_results else None
                if last_iter_output:
                    flattened_so_far = []
                    for iter_results in all_results:
                        flattened_so_far.extend(iter_results)

                    return StepOutput(
                        step_name=self.name,
                        step_id=str(uuid4()),
                        step_type=StepType.LOOP,
                        content=f"Loop {self.name} completed iteration {iteration}/{self.max_iterations}",
                        success=True,
                        steps=flattened_so_far,
                        requires_iteration_review_pause=True,
                    )

            # Carry forward output to next iteration
            if self.forward_iteration_output:
                step_input = current_step_input

        log_debug(f"Loop End: {self.name} ({iteration} iterations)", center=True, symbol="=")

        # Return flattened results from all iterations
        flattened_results = []
        for iteration_results in all_results:
            flattened_results.extend(iteration_results)

        return StepOutput(
            step_name=self.name,
            step_id=loop_step_id,
            step_type=StepType.LOOP,
            content=f"Loop {self.name} completed {iteration} iterations with {len(flattened_results)} total steps",
            success=all(result.success for result in flattened_results) if flattened_results else True,
            stop=any(result.stop for result in flattened_results) if flattened_results else False,
            steps=flattened_results,
        )

    def execute_stream(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        stream_events: bool = False,
        stream_executor_events: bool = True,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
        step_index: Optional[Union[int, tuple]] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        parent_step_id: Optional[str] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_from_iteration: int = 0,
        previous_iteration_results: Optional[List[List[StepOutput]]] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> Iterator[Union[WorkflowRunOutputEvent, StepOutput]]:
        """Execute loop steps with streaming support - mirrors workflow execution logic"""
        log_debug(f"Loop Start: {self.name}", center=True, symbol="=")

        # Prepare steps first
        self._prepare_steps()

        resume_step_index: Optional[int] = None
        resumed_iteration_results: List[StepOutput] = []
        resumed_loop_step_outputs: Dict[str, StepOutput] = {}
        resumed_current_step_input = step_input
        resume_child_context: Optional[Dict[str, Any]] = None

        if resume_pause_context is not None:
            (
                loop_step_id,
                all_results,
                iteration,
                step_input,
                resume_step_index,
                resumed_iteration_results,
                resumed_loop_step_outputs,
                resumed_current_step_input,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            loop_step_id = str(uuid4())
            all_results = list(previous_iteration_results) if previous_iteration_results else []
            iteration = resume_from_iteration

            if stream_events and workflow_run_response:
                # Yield loop started event
                yield LoopExecutionStartedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    max_iterations=self.max_iterations,
                    step_id=loop_step_id,
                    parent_step_id=parent_step_id,
                )

        early_termination = False

        while iteration < self.max_iterations:
            if workflow_run_response and workflow_run_response.run_id:
                raise_if_cancelled(workflow_run_response.run_id)
            log_debug(f"Loop iteration {iteration + 1}/{self.max_iterations}")

            is_resuming_iteration = resume_step_index is not None
            if not is_resuming_iteration and stream_events and workflow_run_response:
                # Yield iteration started event
                yield LoopIterationStartedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    iteration=iteration + 1,
                    max_iterations=self.max_iterations,
                    step_id=loop_step_id,
                    parent_step_id=parent_step_id,
                )

            # Execute all steps in this iteration - mirroring workflow logic
            if is_resuming_iteration and resume_step_index is not None:
                start_inner_idx = resume_step_index
                iteration_results = resumed_iteration_results
                current_step_input = resumed_current_step_input
                loop_step_outputs = resumed_loop_step_outputs
                active_child_context = resume_child_context
                resume_step_index = None
                resume_child_context = None
            else:
                start_inner_idx = 0
                iteration_results = []
                current_step_input = step_input
                loop_step_outputs = {}
                active_child_context = None

            for i in range(start_inner_idx, len(self.steps)):
                step = self.steps[i]
                step_outputs_for_iteration = []

                # Loop children always get sequential sub-indices: parent_index.1, parent_index.2, etc.
                if step_index is None or isinstance(step_index, int):
                    # Loop is a main step
                    composite_step_index = (step_index if step_index is not None else 0, i)
                else:
                    # Loop is a nested step - extend the tuple
                    composite_step_index = step_index + (i,)

                if is_resuming_iteration and i == start_inner_idx:
                    if active_child_context is not None:
                        for event in step.execute_stream(  # type: ignore[union-attr]
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            stream_events=stream_events,
                            stream_executor_events=stream_executor_events,
                            workflow_run_response=workflow_run_response,
                            step_index=composite_step_index,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            run_context=run_context,
                            session_state=session_state,
                            parent_step_id=loop_step_id,
                            add_workflow_history_to_steps=add_workflow_history_to_steps,
                            workflow_session=workflow_session,
                            num_history_runs=num_history_runs,
                            background_tasks=background_tasks,
                            add_dependencies_to_context=add_dependencies_to_context,
                            add_session_state_to_context=add_session_state_to_context,
                            resume_pause_context=active_child_context,
                            resumed_step_output=resumed_step_output,
                        ):
                            if isinstance(event, StepOutput):
                                step_outputs_for_iteration.append(event)
                                iteration_results.append(event)
                            else:
                                yield event
                    elif resumed_step_output is not None:
                        step_outputs_for_iteration.append(resumed_step_output)
                        iteration_results.append(resumed_step_output)
                else:
                    # Stream step execution
                    for event in step.execute_stream(  # type: ignore[union-attr]
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        stream_events=stream_events,
                        stream_executor_events=stream_executor_events,
                        workflow_run_response=workflow_run_response,
                        step_index=composite_step_index,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        run_context=run_context,
                        session_state=session_state,
                        parent_step_id=loop_step_id,
                        add_workflow_history_to_steps=add_workflow_history_to_steps,
                        workflow_session=workflow_session,
                        num_history_runs=num_history_runs,
                        background_tasks=background_tasks,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                    ):
                        if isinstance(event, StepOutput):
                            step_outputs_for_iteration.append(event)
                            iteration_results.append(event)
                        else:
                            # Yield other events (streaming content, step events, etc.)
                            yield event

                # Check if inner step is paused (HITL propagation)
                if step_outputs_for_iteration and getattr(step_outputs_for_iteration[-1], "is_paused", False):
                    prior_iteration_results = iteration_results[
                        : len(iteration_results) - len(step_outputs_for_iteration)
                    ]
                    yield self._build_paused_step_output(
                        loop_step_id,
                        iteration,
                        i,
                        step_input,
                        current_step_input,
                        loop_step_outputs,
                        all_results,
                        prior_iteration_results,
                        step_outputs_for_iteration,
                        getattr(step_outputs_for_iteration[-1], "pause_context", None),
                    )
                    return

                # Update loop_step_outputs with this step's output
                if step_outputs_for_iteration:
                    step_name = getattr(step, "name", f"step_{i + 1}")
                    if len(step_outputs_for_iteration) == 1:
                        loop_step_outputs[step_name] = step_outputs_for_iteration[0]

                        if step_outputs_for_iteration[0].stop:
                            logger.info(f"Early termination requested by step {step_name}")
                            early_termination = True
                            break  # Break out of step loop

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_iteration[0], loop_step_outputs
                        )
                    else:
                        # Use last output
                        loop_step_outputs[step_name] = step_outputs_for_iteration[-1]

                        if any(output.stop for output in step_outputs_for_iteration):
                            logger.info(f"Early termination requested by step {step_name}")
                            early_termination = True
                            break  # Break out of step loop

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_iteration, loop_step_outputs
                        )

            all_results.append(iteration_results)
            iteration += 1

            # Check end condition
            should_continue = True
            if self._evaluate_end_condition(iteration_results, iteration):
                should_continue = False
                log_debug("End condition met, loop will stop")

            if early_termination:
                should_continue = False
                log_debug(f"Loop ending early due to step termination request at iteration {iteration}")

            if stream_events and workflow_run_response:
                # Yield iteration completed event
                yield LoopIterationCompletedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    iteration=iteration,
                    max_iterations=self.max_iterations,
                    iteration_results=iteration_results,
                    should_continue=should_continue,
                    step_id=loop_step_id,
                    parent_step_id=parent_step_id,
                )

            if not should_continue:
                log_debug(f"Loop ending early at iteration {iteration}")
                break

            # Per-iteration review: pause for human review before continuing
            if self.human_review.requires_iteration_review and iteration < self.max_iterations:
                last_iter_output = iteration_results[-1] if iteration_results else None
                if last_iter_output:
                    flattened_so_far = []
                    for iter_results in all_results:
                        flattened_so_far.extend(iter_results)

                    review_output = StepOutput(
                        step_name=self.name,
                        step_id=str(uuid4()),
                        step_type=StepType.LOOP,
                        content=f"Loop {self.name} completed iteration {iteration}/{self.max_iterations}",
                        success=True,
                        steps=flattened_so_far,
                        requires_iteration_review_pause=True,
                    )
                    yield review_output
                    return

            # Carry forward output to next iteration
            if self.forward_iteration_output:
                step_input = current_step_input

        log_debug(f"Loop End: {self.name} ({iteration} iterations)", center=True, symbol="=")

        if stream_events and workflow_run_response:
            # Yield loop completed event
            yield LoopExecutionCompletedEvent(
                run_id=workflow_run_response.run_id or "",
                workflow_name=workflow_run_response.workflow_name or "",
                workflow_id=workflow_run_response.workflow_id or "",
                session_id=workflow_run_response.session_id or "",
                step_name=self.name,
                step_index=step_index,
                total_iterations=iteration,
                max_iterations=self.max_iterations,
                all_results=all_results,
                step_id=loop_step_id,
                parent_step_id=parent_step_id,
            )

        flattened_results = []
        for iteration_results in all_results:
            flattened_results.extend(iteration_results)

        yield StepOutput(
            step_name=self.name,
            step_id=loop_step_id,
            step_type=StepType.LOOP,
            content=f"Loop {self.name} completed {iteration} iterations with {len(flattened_results)} total steps",
            success=all(result.success for result in flattened_results) if flattened_results else True,
            stop=any(result.stop for result in flattened_results) if flattened_results else False,
            steps=flattened_results,
        )

    async def aexecute(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_from_iteration: int = 0,
        previous_iteration_results: Optional[List[List[StepOutput]]] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> StepOutput:
        """Execute loop steps asynchronously with iteration control - mirrors workflow execution logic"""
        # Use workflow logger for async loop orchestration
        log_debug(f"Loop Start: {self.name}", center=True, symbol="=")

        # Prepare steps first
        self._prepare_steps()

        resume_step_index: Optional[int] = None
        resumed_iteration_results: List[StepOutput] = []
        resumed_loop_step_outputs: Dict[str, StepOutput] = {}
        resumed_current_step_input = step_input
        resume_child_context: Optional[Dict[str, Any]] = None

        if resume_pause_context is not None:
            (
                loop_step_id,
                all_results,
                iteration,
                step_input,
                resume_step_index,
                resumed_iteration_results,
                resumed_loop_step_outputs,
                resumed_current_step_input,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            loop_step_id = str(uuid4())
            all_results = list(previous_iteration_results) if previous_iteration_results else []
            iteration = resume_from_iteration
        early_termination = False

        while iteration < self.max_iterations:
            if workflow_run_response and workflow_run_response.run_id:
                await araise_if_cancelled(workflow_run_response.run_id)
            # Execute all steps in this iteration - mirroring workflow logic
            is_resuming_iteration = resume_step_index is not None
            if is_resuming_iteration and resume_step_index is not None:
                start_inner_idx = resume_step_index
                iteration_results = resumed_iteration_results
                current_step_input = resumed_current_step_input
                loop_step_outputs = resumed_loop_step_outputs
                active_child_context = resume_child_context
                resume_step_index = None
                resume_child_context = None
            else:
                start_inner_idx = 0
                iteration_results = []
                current_step_input = step_input
                loop_step_outputs = {}  # Track outputs within this loop iteration
                active_child_context = None

            for i in range(start_inner_idx, len(self.steps)):
                step = self.steps[i]
                if is_resuming_iteration and i == start_inner_idx:
                    if active_child_context is not None:
                        step_output = await step.aexecute(  # type: ignore[union-attr]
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
                            resume_pause_context=active_child_context,
                            resumed_step_output=resumed_step_output,
                        )
                    else:
                        step_output = resumed_step_output if resumed_step_output is not None else StepOutput(content="")
                else:
                    step_output = await step.aexecute(  # type: ignore[union-attr]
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

                # Check if inner step is paused (HITL propagation)
                if isinstance(step_output, list):
                    if step_output and getattr(step_output[-1], "is_paused", False):
                        return self._build_paused_step_output(
                            loop_step_id,
                            iteration,
                            i,
                            step_input,
                            current_step_input,
                            loop_step_outputs,
                            all_results,
                            iteration_results,
                            step_output,
                            getattr(step_output[-1], "pause_context", None),
                        )
                elif getattr(step_output, "is_paused", False):
                    return self._build_paused_step_output(
                        loop_step_id,
                        iteration,
                        i,
                        step_input,
                        current_step_input,
                        loop_step_outputs,
                        all_results,
                        iteration_results,
                        [step_output],
                        getattr(step_output, "pause_context", None),
                    )

                # Handle both single StepOutput and List[StepOutput] (from Loop/Condition steps)
                if isinstance(step_output, list):
                    # This is a step that returns multiple outputs (Loop, Condition etc.)
                    iteration_results.extend(step_output)
                    if step_output:  # Add last output to loop tracking
                        step_name = getattr(step, "name", f"step_{i + 1}")
                        loop_step_outputs[step_name] = step_output[-1]

                        if any(output.stop for output in step_output):
                            logger.info(f"Early termination requested by step {step_name}")
                            early_termination = True
                            break
                else:
                    # Single StepOutput
                    iteration_results.append(step_output)
                    step_name = getattr(step, "name", f"step_{i + 1}")
                    loop_step_outputs[step_name] = step_output

                    if step_output.stop:
                        logger.info(f"Early termination requested by step {step_name}")
                        early_termination = True
                        break

                # Update step input for next step
                current_step_input = self._update_step_input_from_outputs(
                    current_step_input, step_output, loop_step_outputs
                )

            all_results.append(iteration_results)
            iteration += 1

            # Check end condition
            if await self._aevaluate_end_condition(iteration_results, iteration):
                break

            # Break out of iteration loop if early termination was requested
            if early_termination:
                log_debug(f"Loop ending early due to step termination request at iteration {iteration}")
                break

            # Per-iteration review: pause for human review before continuing (async)
            if self.human_review.requires_iteration_review and iteration < self.max_iterations:
                last_iter_output = iteration_results[-1] if iteration_results else None
                if last_iter_output:
                    flattened_so_far = []
                    for iter_results in all_results:
                        flattened_so_far.extend(iter_results)

                    return StepOutput(
                        step_name=self.name,
                        step_id=str(uuid4()),
                        step_type=StepType.LOOP,
                        content=f"Loop {self.name} completed iteration {iteration}/{self.max_iterations}",
                        success=True,
                        steps=flattened_so_far,
                        requires_iteration_review_pause=True,
                    )

            # Carry forward output to next iteration
            if self.forward_iteration_output:
                step_input = current_step_input

        log_debug(f"Async Loop End: {self.name} ({iteration} iterations)", center=True, symbol="=")

        # Return flattened results from all iterations
        flattened_results = []
        for iteration_results in all_results:
            flattened_results.extend(iteration_results)

        return StepOutput(
            step_name=self.name,
            step_id=loop_step_id,
            step_type=StepType.LOOP,
            content=f"Loop {self.name} completed {iteration} iterations with {len(flattened_results)} total steps",
            success=all(result.success for result in flattened_results) if flattened_results else True,
            stop=any(result.stop for result in flattened_results) if flattened_results else False,
            steps=flattened_results,
        )

    async def aexecute_stream(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        stream_events: bool = False,
        stream_executor_events: bool = True,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
        step_index: Optional[Union[int, tuple]] = None,
        store_executor_outputs: bool = True,
        workflow_media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        parent_step_id: Optional[str] = None,
        workflow_session: Optional[WorkflowSession] = None,
        add_workflow_history_to_steps: Optional[bool] = False,
        num_history_runs: int = 3,
        background_tasks: Optional[Any] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        resume_from_iteration: int = 0,
        previous_iteration_results: Optional[List[List[StepOutput]]] = None,
        resume_pause_context: Optional[Dict[str, Any]] = None,
        resumed_step_output: Optional[StepOutput] = None,
    ) -> AsyncIterator[Union[WorkflowRunOutputEvent, TeamRunOutputEvent, RunOutputEvent, StepOutput]]:
        """Execute loop steps with async streaming support - mirrors workflow execution logic"""
        log_debug(f"Loop Start: {self.name}", center=True, symbol="=")

        # Prepare steps first
        self._prepare_steps()

        resume_step_index: Optional[int] = None
        resumed_iteration_results: List[StepOutput] = []
        resumed_loop_step_outputs: Dict[str, StepOutput] = {}
        resumed_current_step_input = step_input
        resume_child_context: Optional[Dict[str, Any]] = None

        if resume_pause_context is not None:
            (
                loop_step_id,
                all_results,
                iteration,
                step_input,
                resume_step_index,
                resumed_iteration_results,
                resumed_loop_step_outputs,
                resumed_current_step_input,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
        else:
            loop_step_id = str(uuid4())
            all_results = list(previous_iteration_results) if previous_iteration_results else []
            iteration = resume_from_iteration

            if stream_events and workflow_run_response:
                # Yield loop started event
                yield LoopExecutionStartedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    max_iterations=self.max_iterations,
                    step_id=loop_step_id,
                    parent_step_id=parent_step_id,
                )

        early_termination = False

        while iteration < self.max_iterations:
            if workflow_run_response and workflow_run_response.run_id:
                await araise_if_cancelled(workflow_run_response.run_id)
            log_debug(f"Async loop iteration {iteration + 1}/{self.max_iterations}")

            is_resuming_iteration = resume_step_index is not None
            if not is_resuming_iteration and stream_events and workflow_run_response:
                # Yield iteration started event
                yield LoopIterationStartedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    iteration=iteration + 1,
                    max_iterations=self.max_iterations,
                    step_id=loop_step_id,
                    parent_step_id=parent_step_id,
                )

            # Execute all steps in this iteration - mirroring workflow logic
            if is_resuming_iteration and resume_step_index is not None:
                start_inner_idx = resume_step_index
                iteration_results = resumed_iteration_results
                current_step_input = resumed_current_step_input
                loop_step_outputs = resumed_loop_step_outputs
                active_child_context = resume_child_context
                resume_step_index = None
                resume_child_context = None
            else:
                start_inner_idx = 0
                iteration_results = []
                current_step_input = step_input
                loop_step_outputs = {}  # Track outputs within this loop iteration
                active_child_context = None

            for i in range(start_inner_idx, len(self.steps)):
                step = self.steps[i]
                step_outputs_for_iteration = []

                # Loop children always get sequential sub-indices: parent_index.1, parent_index.2, etc.
                if step_index is None or isinstance(step_index, int):
                    # Loop is a main step
                    composite_step_index = (step_index if step_index is not None else 0, i)
                else:
                    # Loop is a nested step - extend the tuple
                    composite_step_index = step_index + (i,)

                if is_resuming_iteration and i == start_inner_idx:
                    if active_child_context is not None:
                        async for event in step.aexecute_stream(  # type: ignore[union-attr]
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            stream_events=stream_events,
                            stream_executor_events=stream_executor_events,
                            workflow_run_response=workflow_run_response,
                            step_index=composite_step_index,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            run_context=run_context,
                            session_state=session_state,
                            parent_step_id=loop_step_id,
                            workflow_session=workflow_session,
                            add_workflow_history_to_steps=add_workflow_history_to_steps,
                            num_history_runs=num_history_runs,
                            background_tasks=background_tasks,
                            add_dependencies_to_context=add_dependencies_to_context,
                            add_session_state_to_context=add_session_state_to_context,
                            resume_pause_context=active_child_context,
                            resumed_step_output=resumed_step_output,
                        ):
                            if isinstance(event, StepOutput):
                                step_outputs_for_iteration.append(event)
                                iteration_results.append(event)
                            else:
                                yield event
                    elif resumed_step_output is not None:
                        step_outputs_for_iteration.append(resumed_step_output)
                        iteration_results.append(resumed_step_output)
                else:
                    # Stream step execution - mirroring workflow logic
                    async for event in step.aexecute_stream(  # type: ignore[union-attr]
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        stream_events=stream_events,
                        stream_executor_events=stream_executor_events,
                        workflow_run_response=workflow_run_response,
                        step_index=composite_step_index,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        run_context=run_context,
                        session_state=session_state,
                        parent_step_id=loop_step_id,
                        workflow_session=workflow_session,
                        add_workflow_history_to_steps=add_workflow_history_to_steps,
                        num_history_runs=num_history_runs,
                        background_tasks=background_tasks,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                    ):
                        if isinstance(event, StepOutput):
                            step_outputs_for_iteration.append(event)
                            iteration_results.append(event)
                        else:
                            # Yield other events (streaming content, step events, etc.)
                            yield event

                # Check if inner step is paused (HITL propagation)
                if step_outputs_for_iteration and getattr(step_outputs_for_iteration[-1], "is_paused", False):
                    prior_iteration_results = iteration_results[
                        : len(iteration_results) - len(step_outputs_for_iteration)
                    ]
                    yield self._build_paused_step_output(
                        loop_step_id,
                        iteration,
                        i,
                        step_input,
                        current_step_input,
                        loop_step_outputs,
                        all_results,
                        prior_iteration_results,
                        step_outputs_for_iteration,
                        getattr(step_outputs_for_iteration[-1], "pause_context", None),
                    )
                    return

                # Update loop_step_outputs with this step's output
                if step_outputs_for_iteration:
                    step_name = getattr(step, "name", f"step_{i + 1}")
                    if len(step_outputs_for_iteration) == 1:
                        loop_step_outputs[step_name] = step_outputs_for_iteration[0]

                        if step_outputs_for_iteration[0].stop:
                            logger.info(f"Early termination requested by step {step_name}")
                            early_termination = True
                            break  # Break out of step loop

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_iteration[0], loop_step_outputs
                        )
                    else:
                        # Use last output
                        loop_step_outputs[step_name] = step_outputs_for_iteration[-1]

                        if any(output.stop for output in step_outputs_for_iteration):
                            logger.info(f"Early termination requested by step {step_name}")
                            early_termination = True
                            break  # Break out of step loop

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_iteration, loop_step_outputs
                        )

            all_results.append(iteration_results)
            iteration += 1

            # Check end condition
            should_continue = True
            if await self._aevaluate_end_condition(iteration_results, iteration):
                should_continue = False
                log_debug("End condition met, loop will stop")

            if early_termination:
                should_continue = False
                log_debug(f"Loop ending early due to step termination request at iteration {iteration}")

            if stream_events and workflow_run_response:
                # Yield iteration completed event
                yield LoopIterationCompletedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    iteration=iteration,
                    max_iterations=self.max_iterations,
                    iteration_results=iteration_results,
                    should_continue=should_continue,
                    step_id=loop_step_id,
                    parent_step_id=parent_step_id,
                )

            if not should_continue:
                log_debug(f"Loop ending early at iteration {iteration}")
                break

            # Per-iteration review: pause for human review before continuing
            if self.human_review.requires_iteration_review and iteration < self.max_iterations:
                last_iter_output = iteration_results[-1] if iteration_results else None
                if last_iter_output:
                    flattened_so_far = []
                    for iter_results in all_results:
                        flattened_so_far.extend(iter_results)

                    review_output = StepOutput(
                        step_name=self.name,
                        step_id=str(uuid4()),
                        step_type=StepType.LOOP,
                        content=f"Loop {self.name} completed iteration {iteration}/{self.max_iterations}",
                        success=True,
                        steps=flattened_so_far,
                        requires_iteration_review_pause=True,
                    )
                    yield review_output
                    return

            # Carry forward output to next iteration
            if self.forward_iteration_output:
                step_input = current_step_input

        log_debug(f"Loop End: {self.name} ({iteration} iterations)", center=True, symbol="=")

        if stream_events and workflow_run_response:
            # Yield loop completed event
            yield LoopExecutionCompletedEvent(
                run_id=workflow_run_response.run_id or "",
                workflow_name=workflow_run_response.workflow_name or "",
                workflow_id=workflow_run_response.workflow_id or "",
                session_id=workflow_run_response.session_id or "",
                step_name=self.name,
                step_index=step_index,
                total_iterations=iteration,
                max_iterations=self.max_iterations,
                all_results=all_results,
                step_id=loop_step_id,
                parent_step_id=parent_step_id,
            )

        flattened_results = []
        for iteration_results in all_results:
            flattened_results.extend(iteration_results)

        yield StepOutput(
            step_name=self.name,
            step_id=loop_step_id,
            step_type=StepType.LOOP,
            content=f"Loop {self.name} completed {iteration} iterations with {len(flattened_results)} total steps",
            success=all(result.success for result in flattened_results) if flattened_results else True,
            stop=any(result.stop for result in flattened_results) if flattened_results else False,
            steps=flattened_results,
        )
