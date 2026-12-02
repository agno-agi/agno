import inspect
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
    RouterExecutionCompletedEvent,
    RouterExecutionStartedEvent,
    WorkflowRunOutput,
    WorkflowRunOutputEvent,
)
from agno.session.workflow import WorkflowSession
from agno.utils.log import log_debug, log_error, log_warning, logger
from agno.workflow.cel import CEL_AVAILABLE, evaluate_cel_router_selector, is_cel_expression
from agno.workflow.step import Step, UnresolvableCallableError
from agno.workflow.types import (
    HumanReview,
    OnReject,
    StepInput,
    StepOutput,
    StepRequirement,
    StepType,
    UserInputField,
)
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
class Router:
    """A router that dynamically selects which step(s) to execute based on input.

    The Router can operate in three modes:
    1. Programmatic selection: Use a `selector` function to determine which steps to execute
    2. CEL expression: Use a CEL expression string that returns a step name
    3. HITL selection: Set `requires_user_input=True` to pause and let the user choose

    The selector can be:
        - A callable function that takes StepInput and returns step(s)
        - A CEL (Common Expression Language) expression string that returns a step name

    CEL expressions for selector have access to (same as Condition, plus step_choices):
        - input: The workflow input as a string
        - previous_step_content: Content from the previous step
        - previous_step_outputs: Map of step name to content string from all previous steps
        - additional_data: Map of additional data passed to the workflow
        - session_state: Map of session state values
        - step_choices: List of step names available to the selector

    CEL expressions must return the name of a step from choices.

    Example CEL expressions:
        - 'input.contains("video") ? "video_step" : "image_step"'
        - 'additional_data.route'
        - 'previous_step_outputs.classifier.contains("billing") ? "Billing" : "Support"'

    When using HITL mode:
    - Set `requires_user_input=True`
    - Optionally provide `user_input_message` for the prompt
    - The workflow will pause and present the user with the available `choices`
    - User selects one or more choices by name
    - The Router then executes the selected steps
    """

    # Available steps that can be selected
    choices: WorkflowSteps

    # Router function or CEL expression that selects step(s) to execute (optional if using HITL)
    selector: Optional[
        Union[
            Callable[[StepInput], Union[WorkflowSteps, List[WorkflowSteps]]],
            Callable[[StepInput], Awaitable[Union[WorkflowSteps, List[WorkflowSteps]]]],
            str,  # CEL expression returning step name
        ]
    ] = None

    name: Optional[str] = None
    description: Optional[str] = None

    human_review: HumanReview = field(default_factory=HumanReview)

    def __post_init__(self) -> None:
        from agno.workflow.types import validate_human_review_for_router

        validate_human_review_for_router(self.human_review)

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "type": "Router",
            "name": self.name,
            "description": self.description,
            "choices": [step.to_dict() for step in self.choices if hasattr(step, "to_dict")],
        }
        # Serialize selector
        if self.selector is None:
            result["selector"] = None
            result["selector_type"] = None
        elif callable(self.selector):
            result["selector"] = self.selector.__name__
            result["selector_type"] = "function"
        elif isinstance(self.selector, str):
            result["selector"] = self.selector
            result["selector_type"] = "cel"
        else:
            raise ValueError(f"Invalid selector type: {type(self.selector).__name__}")

        if self.human_review:
            result["human_review"] = self.human_review.to_dict()

        return result

    def create_step_requirement(
        self,
        step_index: int,
        step_input: StepInput,
        for_route_selection: bool = False,
    ) -> StepRequirement:
        """Create a StepRequirement for HITL pause.

        This method handles both:
        1. Confirmation mode (requires_confirmation=True): Asks user to confirm before executing
        2. Route selection mode (requires_user_input=True): Asks user to select which routes to execute

        Args:
            step_index: Index of the router in the workflow.
            step_input: The prepared input for the router.
            for_route_selection: If True, creates a requirement for route selection (user chooses routes).
                                 If False, creates a requirement for confirmation (user confirms execution).

        Returns:
            StepRequirement configured for this router's HITL needs.
        """
        step_name = self.name or f"router_{step_index + 1}"

        if for_route_selection:
            # Route selection mode - user selects which routes to execute
            choice_names = self._get_choice_names()

            # Build user input schema for selection (optional, for display purposes)
            user_input_schema = self.human_review.user_input_schema
            if user_input_schema:
                schema = [UserInputField.from_dict(f) if isinstance(f, dict) else f for f in user_input_schema]
            else:
                schema = None  # Route selection uses available_choices, not user_input_schema

            return StepRequirement(
                step_id=str(uuid4()),
                step_name=step_name,
                step_index=step_index,
                step_type="Router",
                requires_route_selection=True,
                user_input_message=self.human_review.user_input_message
                or f"Select a route from: {', '.join(choice_names)}",
                user_input_schema=schema,
                available_choices=choice_names,
                allow_multiple_selections=self.human_review.allow_multiple_selections,
                step_input=step_input,
            )
        else:
            # Confirmation mode - user confirms before execution
            on_reject = self.human_review.on_reject
            return StepRequirement(
                step_id=str(uuid4()),
                step_name=step_name,
                step_index=step_index,
                step_type="Router",
                requires_confirmation=self.human_review.requires_confirmation,
                confirmation_message=self.human_review.confirmation_message
                or f"Execute router '{self.name or 'router'}' with selected steps?",
                on_reject=on_reject.value if isinstance(on_reject, OnReject) else str(on_reject),
                requires_user_input=False,
                step_input=step_input,
            )

    def create_output_review_requirement(
        self,
        step_index: int,
        step_input: StepInput,
        step_output: StepOutput,
        retry_count: int = 0,
    ) -> StepRequirement:
        """Create a StepRequirement for post-execution output review on a Router.

        The router has already executed a branch. The user reviews the output and can:
        - Approve (confirm) -> continue to the next workflow step
        - Re-route (reject with on_reject=retry) -> discard output, pick a different branch
        - Cancel (reject with on_reject=cancel) -> cancel the workflow

        Args:
            step_index: Index of the router in the workflow.
            step_input: The input that was used for the router.
            step_output: The output produced by the executed branch.
            retry_count: Number of times a different branch has been selected.

        Returns:
            StepRequirement configured for post-execution output review.
        """
        step_name = self.name or f"router_{step_index + 1}"
        choice_names = self._get_choice_names()
        message = self.human_review.output_review_message or f"Review output of router '{step_name}'?"

        on_reject = self.human_review.on_reject
        return StepRequirement(
            step_id=str(uuid4()),
            step_name=step_name,
            step_index=step_index,
            step_type="Router",
            requires_output_review=True,
            output_review_message=message,
            requires_confirmation=True,
            confirmation_message=message,
            on_reject=on_reject.value if isinstance(on_reject, OnReject) else str(on_reject),
            step_output=step_output,
            is_post_execution=True,
            retry_count=retry_count,
            max_retries=self.human_review.max_retries,
            # Include available choices so the user can re-route on reject
            available_choices=choice_names,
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
    ) -> "Router":
        from agno.workflow.condition import Condition
        from agno.workflow.loop import Loop
        from agno.workflow.parallel import Parallel
        from agno.workflow.steps import Steps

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
                return Steps.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Condition":
                return Condition.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            elif step_type == "Router":
                return cls.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )
            else:
                return Step.from_dict(
                    step_data, registry=registry, db=db, links=links, strict=strict, branch_suffix=suffix
                )

        # Deserialize selector
        selector_data = data.get("selector")
        selector_type = data.get("selector_type")

        selector: Any = None
        if selector_data is None:
            # Selector is optional when using HITL
            selector = None
        elif isinstance(selector_data, str):
            # Determine if this is a CEL expression or a function name
            if selector_type == "cel" or (selector_type is None and is_cel_expression(selector_data)):
                # CEL expression - use as-is
                selector = selector_data
            else:
                # Function name - look up in registry
                func = registry.get_function(selector_data) if registry else None
                if func is None:
                    if registry:
                        message = f"Selector function '{selector_data}' not found in registry"
                    else:
                        message = f"Registry required to deserialize selector function '{selector_data}'"
                    if strict:
                        from agno.exceptions import ComponentRehydrationError

                        raise ComponentRehydrationError(message)
                    from agno.workflow.step import _unresolvable_callable_placeholder

                    log_warning(message)
                    func = _unresolvable_callable_placeholder("Router selector", selector_data)
                selector = func
        else:
            raise ValueError(f"Invalid selector type in data: {type(selector_data).__name__}")

        if data.get("human_review"):
            human_review = HumanReview.from_dict(data["human_review"])
        else:
            from agno.workflow.utils.hitl import drop_legacy_hitl_keys

            drop_legacy_hitl_keys(data, StepType.ROUTER)
            human_review = HumanReview()

        return cls(
            selector=selector,
            choices=[deserialize_step(step) for step in data.get("choices", [])],
            name=data.get("name"),
            description=data.get("description"),
            human_review=human_review,
        )

    def _prepare_single_step(self, step: Any) -> Any:
        """Prepare a single step for execution."""
        from agno.agent.agent import Agent
        from agno.agents.base import BaseExternalAgent
        from agno.team.team import Team
        from agno.workflow.condition import Condition
        from agno.workflow.loop import Loop
        from agno.workflow.parallel import Parallel
        from agno.workflow.step import Step
        from agno.workflow.steps import Steps
        from agno.workflow.workflow import Workflow

        if callable(step) and hasattr(step, "__name__"):
            return Step(name=step.__name__, description="User-defined callable step", executor=step)
        elif isinstance(step, (Agent, BaseExternalAgent)):
            return Step(name=step.name, description=step.description, agent=step)
        elif isinstance(step, Team):
            return Step(name=step.name, description=step.description, team=step)
        elif isinstance(step, Workflow):
            return Step(name=step.name, description=step.description, workflow=step)
        elif isinstance(step, (Step, Steps, Loop, Parallel, Condition, Router)):
            return step
        else:
            raise ValueError(f"Invalid step type: {type(step).__name__}")

    def _prepare_steps(self):
        """Prepare the steps for execution - mirrors workflow logic"""
        from agno.workflow.steps import Steps

        prepared_steps: WorkflowSteps = []
        for step in self.choices:
            if isinstance(step, list):
                # Handle nested list of steps - wrap in Steps container
                nested_prepared = [self._prepare_single_step(s) for s in step]
                # Create a Steps container with a generated name
                steps_container = Steps(
                    name=f"steps_group_{len(prepared_steps)}",
                    steps=nested_prepared,
                )
                prepared_steps.append(steps_container)
            else:
                prepared_steps.append(self._prepare_single_step(step))

        self.steps = prepared_steps
        # Build name-to-step mapping for string-based selection (used by CEL and callable selectors)
        self._step_name_map: Dict[str, Any] = {}
        for step in self.steps:
            if hasattr(step, "name") and step.name:
                self._step_name_map[step.name] = step

    def _get_choice_names(self) -> List[str]:
        """Get the names of all available choices for HITL display."""
        if not hasattr(self, "steps"):
            self._prepare_steps()
        names = []
        for step in self.steps:
            name = getattr(step, "name", None)
            if name:
                names.append(name)
        return names

    def _get_step_by_name(self, name: str) -> Optional[Step]:
        """Get a step by its name."""
        if not hasattr(self, "steps"):
            self._prepare_steps()
        for step in self.steps:
            if getattr(step, "name", None) == name:
                return step  # type: ignore[return-value]
        return None

    def _get_steps_from_user_selection(self, selection: Union[str, List[str]]) -> List[Step]:
        """Get steps based on user selection (by name)."""
        if isinstance(selection, str):
            selection = [selection]

        selected_steps = []
        for name in selection:
            step = self._get_step_by_name(name.strip())
            if step:
                selected_steps.append(step)
            else:
                logger.warning(f"Router: Unknown choice '{name}', skipping")

        return selected_steps

    @property
    def requires_hitl(self) -> bool:
        """Check if this router requires any form of HITL."""
        return self.human_review.requires_user_input

    def _update_step_input_from_outputs(
        self,
        step_input: StepInput,
        step_outputs: Union[StepOutput, List[StepOutput]],
        router_step_outputs: Optional[Dict[str, StepOutput]] = None,
    ) -> StepInput:
        """Helper to update step input from step outputs - mirrors Loop logic"""
        current_images = step_input.images or []
        current_videos = step_input.videos or []
        current_audio = step_input.audio or []
        current_files = step_input.files or []

        if isinstance(step_outputs, list):
            all_images = sum([out.images or [] for out in step_outputs], [])
            all_videos = sum([out.videos or [] for out in step_outputs], [])
            all_audio = sum([out.audio or [] for out in step_outputs], [])
            all_files = sum([out.files or [] for out in step_outputs], [])
            previous_step_content = step_outputs[-1].content if step_outputs else None
        else:
            all_images = step_outputs.images or []
            all_videos = step_outputs.videos or []
            all_audio = step_outputs.audio or []
            all_files = step_outputs.files or []
            previous_step_content = step_outputs.content

        updated_previous_step_outputs = {}
        if step_input.previous_step_outputs:
            updated_previous_step_outputs.update(step_input.previous_step_outputs)
        if router_step_outputs:
            updated_previous_step_outputs.update(router_step_outputs)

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

    def _resolve_selector_result(self, result: Any) -> List[Any]:
        """Resolve selector result to a list of steps, handling strings, Steps, and lists.

        This unified resolver handles:
        - String step names (from CEL expressions or callable selectors)
        - Step objects directly returned by callable selectors
        - Lists of strings or Steps
        """
        from agno.workflow.condition import Condition
        from agno.workflow.loop import Loop
        from agno.workflow.parallel import Parallel
        from agno.workflow.steps import Steps

        if result is None:
            return []

        # Handle string - look up by name in the step_name_map
        if isinstance(result, str):
            if result in self._step_name_map:
                return [self._step_name_map[result]]
            else:
                available_steps = list(self._step_name_map.keys())
                logger.warning(
                    f"Router '{self.name}' selector returned unknown step name: '{result}'. "
                    f"Available step names are: {available_steps}. "
                    f"Make sure the selector returns one of the available step names."
                )
                return []

        # Handle step types (Step, Steps, Loop, Parallel, Condition, Router)
        if isinstance(result, (Step, Steps, Loop, Parallel, Condition, Router)):
            # Validate that the returned step is in the router's choices
            step_name = getattr(result, "name", None)
            if step_name and step_name not in self._step_name_map:
                available_steps = list(self._step_name_map.keys())
                logger.warning(
                    f"Router '{self.name}' selector returned a Step '{step_name}' that is not in choices. "
                    f"Available step names are: {available_steps}. "
                    f"The step will still be executed, but this may indicate a configuration error."
                )
            return [result]

        # Handle list of results (could be strings, Steps, or mixed)
        if isinstance(result, list):
            resolved = []
            for item in result:
                resolved.extend(self._resolve_selector_result(item))
            return resolved

        logger.warning(f"Router selector returned unexpected type: {type(result)}")
        return []

    def _selector_has_step_choices_param(self) -> bool:
        """Check if the selector function has a step_choices parameter"""
        if not callable(self.selector):
            return False

        try:
            sig = inspect.signature(self.selector)
            return "step_choices" in sig.parameters
        except Exception:
            return False

    def _route_steps(
        self,
        step_input: StepInput,
        session_state: Optional[Dict[str, Any]] = None,
        run_context: Optional[RunContext] = None,
    ) -> List[Step]:  # type: ignore[return-value]
        """Route to the appropriate steps based on input."""
        # Handle CEL expression selector
        if isinstance(self.selector, str):
            if not CEL_AVAILABLE:
                log_error("CEL expression used but cel-python is not installed. Install with: pip install cel-python")
                return []
            try:
                step_names = list(self._step_name_map.keys())
                step_name = evaluate_cel_router_selector(
                    self.selector, step_input, session_state, step_choices=step_names
                )
                return self._resolve_selector_result(step_name)
            except Exception:
                logger.exception("Router CEL evaluation failed")
                return []

        # Handle callable selector
        if callable(self.selector):
            has_run_context = run_context is not None and self._selector_has_run_context_param()
            has_step_choices = self._selector_has_step_choices_param()

            # Build kwargs based on what parameters the selector accepts
            kwargs: Dict[str, Any] = {}
            if has_run_context:
                kwargs["run_context"] = run_context
            if has_step_choices:
                kwargs["step_choices"] = self.steps

            result = self.selector(step_input, **kwargs)  # type: ignore[call-arg]

            return self._resolve_selector_result(result)

        return []

    async def _aroute_steps(
        self,
        step_input: StepInput,
        session_state: Optional[Dict[str, Any]] = None,
        run_context: Optional[RunContext] = None,
    ) -> List[Step]:  # type: ignore[return-value]
        """Async version of step routing."""
        # Handle CEL expression selector (CEL evaluation is synchronous)
        if isinstance(self.selector, str):
            if not CEL_AVAILABLE:
                log_error("CEL expression used but cel-python is not installed. Install with: pip install cel-python")
                return []
            try:
                step_names = list(self._step_name_map.keys())
                step_name = evaluate_cel_router_selector(
                    self.selector, step_input, session_state, step_choices=step_names
                )
                return self._resolve_selector_result(step_name)
            except Exception:
                logger.exception("Router CEL evaluation failed")
                return []

        # Handle callable selector
        if callable(self.selector):
            has_run_context = run_context is not None and self._selector_has_run_context_param()
            has_step_choices = self._selector_has_step_choices_param()

            # Build kwargs based on what parameters the selector accepts
            kwargs: Dict[str, Any] = {}
            if has_run_context:
                kwargs["run_context"] = run_context
            if has_step_choices:
                kwargs["step_choices"] = self.steps

            if inspect.iscoroutinefunction(self.selector):
                result = await self.selector(step_input, **kwargs)  # type: ignore[call-arg]
            else:
                result = self.selector(step_input, **kwargs)  # type: ignore[call-arg]

            return self._resolve_selector_result(result)

        return []

    def _selector_has_run_context_param(self) -> bool:
        """Check if the selector function has a run_context parameter."""
        if not callable(self.selector):
            return False

        try:
            sig = inspect.signature(self.selector)
            return "run_context" in sig.parameters
        except Exception:
            return False

    def _get_selected_choice_indices(self, steps_to_execute: WorkflowSteps) -> List[Optional[int]]:
        """Map selected runtime steps back to indices in self.steps for serializable resume."""
        indices: List[Optional[int]] = []
        for selected in steps_to_execute:
            idx = next((j for j, choice in enumerate(self.steps) if choice is selected), None)
            if idx is None:
                sel_name = getattr(selected, "name", None)
                if sel_name is not None:
                    idx = next(
                        (j for j, choice in enumerate(self.steps) if getattr(choice, "name", None) == sel_name), None
                    )
            indices.append(idx)
        return indices

    def _restore_selected_steps(self, resume_pause_context: Dict[str, Any]) -> Optional[WorkflowSteps]:
        """Reconstruct selected steps from serialized choice indices / names."""
        selected_indices = resume_pause_context.get("selected_choice_indices")
        selected_names = resume_pause_context.get("selected_step_names")
        if not isinstance(selected_indices, list):
            return None
        restored: WorkflowSteps = []
        for pos, choice_idx in enumerate(selected_indices):
            if choice_idx is not None and 0 <= choice_idx < len(self.steps):
                restored.append(self.steps[choice_idx])
            elif isinstance(selected_names, list) and pos < len(selected_names) and selected_names[pos] is not None:
                match = next((c for c in self.steps if getattr(c, "name", None) == selected_names[pos]), None)
                if match is None:
                    return None
                restored.append(match)
            else:
                return None
        return restored

    def _restore_pause_state(
        self,
        step_input: StepInput,
        resume_pause_context: Dict[str, Any],
    ) -> tuple:
        """Restore Router execution state from a serialized pause context."""
        router_step_id = resume_pause_context.get("container_step_id") or str(uuid4())
        all_results = restore_step_outputs_list(resume_pause_context.get("all_results"))
        router_step_outputs = restore_step_outputs_dict(resume_pause_context.get("container_step_outputs"))
        current_step_input = restore_step_input(resume_pause_context.get("current_step_input"), step_input)
        resume_step_index = int(resume_pause_context.get("step_index", 0))
        child_context = resume_pause_context.get("child_context")
        return router_step_id, all_results, current_step_input, router_step_outputs, resume_step_index, child_context

    def _build_paused_step_output(
        self,
        router_step_id: str,
        pause_step_index: int,
        steps_to_execute: WorkflowSteps,
        current_step_input: StepInput,
        router_step_outputs: Dict[str, StepOutput],
        prior_results: List[StepOutput],
        returned_steps: List[StepOutput],
        child_context: Optional[Dict[str, Any]],
    ) -> StepOutput:
        """Build a paused StepOutput carrying serialized Router container state."""
        pause_context = build_container_pause_context(
            "router",
            pause_step_index,
            router_step_id,
            current_step_input,
            router_step_outputs,
            child_context=child_context,
            all_results=prior_results,
            selected_choice_indices=self._get_selected_choice_indices(steps_to_execute),
            selected_step_names=[getattr(s, "name", None) for s in steps_to_execute],
        )
        return StepOutput(
            step_name=self.name,
            step_id=router_step_id,
            step_type=StepType.ROUTER,
            content=f"Router {self.name} paused at inner step",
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
        """Execute the router and its selected steps with sequential chaining"""
        log_debug(f"Router Start: {self.name}", center=True, symbol="-")

        self._prepare_steps()

        resume_step_index = 0
        resume_child_context: Optional[Dict[str, Any]] = None
        restored_steps: Optional[WorkflowSteps] = None
        if resume_pause_context is not None:
            (
                router_step_id,
                all_results,
                current_step_input,
                router_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
            restored_steps = self._restore_selected_steps(resume_pause_context)
        else:
            router_step_id = str(uuid4())
            all_results = []
            current_step_input = step_input
            router_step_outputs = {}

        # Route to appropriate steps
        if restored_steps is not None:
            steps_to_execute = restored_steps
        elif run_context is not None and run_context.session_state is not None:
            steps_to_execute = self._route_steps(
                step_input, session_state=run_context.session_state, run_context=run_context
            )
        else:
            steps_to_execute = self._route_steps(step_input, session_state=session_state, run_context=run_context)
        log_debug(f"Router {self.name}: Selected {len(steps_to_execute)} steps to execute")

        if not steps_to_execute:
            return StepOutput(
                step_name=self.name,
                step_id=router_step_id,
                step_type=StepType.ROUTER,
                content=f"Router {self.name} completed with 0 results (no steps selected)",
                success=True,
            )

        for i in range(resume_step_index, len(steps_to_execute)):
            step = steps_to_execute[i]
            try:
                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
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
                            resume_pause_context=resume_child_context,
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

                # Check for executor HITL pause
                if isinstance(step_output, StepOutput) and getattr(step_output, "is_paused", False):
                    prior_results = list(all_results)
                    all_results.append(step_output)
                    return self._build_paused_step_output(
                        router_step_id,
                        i,
                        steps_to_execute,
                        current_step_input,
                        router_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_output, "pause_context", None),
                    )

                if isinstance(step_output, list) and step_output and getattr(step_output[-1], "is_paused", False):
                    prior_results = list(all_results)
                    all_results.extend(step_output)
                    return self._build_paused_step_output(
                        router_step_id,
                        i,
                        steps_to_execute,
                        current_step_input,
                        router_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_output[-1], "pause_context", None),
                    )

                # Handle both single StepOutput and List[StepOutput]
                if isinstance(step_output, list):
                    all_results.extend(step_output)
                    if step_output:
                        step_name = getattr(step, "name", f"step_{i}")
                        router_step_outputs[step_name] = step_output[-1]

                        if any(output.stop for output in step_output):
                            logger.info(f"Early termination requested by step {step_name}")
                            break
                else:
                    all_results.append(step_output)
                    step_name = getattr(step, "name", f"step_{i}")
                    router_step_outputs[step_name] = step_output

                    if step_output.stop:
                        logger.info(f"Early termination requested by step {step_name}")
                        break

                current_step_input = self._update_step_input_from_outputs(
                    current_step_input, step_output, router_step_outputs
                )

            except RunCancelledException:
                raise
            except UnresolvableCallableError:
                # A placeholder for an unresolved reference can never succeed:
                # converting it to a failed StepOutput would let the run complete.
                raise
            except Exception as e:
                step_name = getattr(step, "name", f"step_{i}")
                logger.exception(f"Router step {step_name} failed")
                error_output = StepOutput(
                    step_name=step_name,
                    content=f"Step {step_name} failed: {str(e)}",
                    success=False,
                    error=str(e),
                )
                all_results.append(error_output)
                break

        log_debug(f"Router End: {self.name} ({len(all_results)} results)", center=True, symbol="-")

        return StepOutput(
            step_name=self.name,
            step_id=router_step_id,
            step_type=StepType.ROUTER,
            content=f"Router {self.name} completed with {len(all_results)} results",
            success=all(result.success for result in all_results) if all_results else True,
            stop=any(result.stop for result in all_results) if all_results else False,
            steps=all_results,
        )

    def execute_stream(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        stream_events: bool = False,
        stream_executor_events: bool = True,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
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
    ) -> Iterator[Union[WorkflowRunOutputEvent, StepOutput]]:
        """Execute the router with streaming support"""
        log_debug(f"Router Start: {self.name}", center=True, symbol="-")

        self._prepare_steps()

        resume_step_index = 0
        resume_child_context: Optional[Dict[str, Any]] = None
        restored_steps: Optional[WorkflowSteps] = None
        if resume_pause_context is not None:
            (
                router_step_id,
                all_results,
                current_step_input,
                router_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
            restored_steps = self._restore_selected_steps(resume_pause_context)
        else:
            router_step_id = str(uuid4())
            all_results = []
            current_step_input = step_input
            router_step_outputs = {}

        # Route to appropriate steps
        if restored_steps is not None:
            steps_to_execute = restored_steps
        elif run_context is not None and run_context.session_state is not None:
            steps_to_execute = self._route_steps(
                step_input, session_state=run_context.session_state, run_context=run_context
            )
        else:
            steps_to_execute = self._route_steps(step_input, session_state=session_state, run_context=run_context)
        log_debug(f"Router {self.name}: Selected {len(steps_to_execute)} steps to execute")

        if resume_pause_context is None and stream_events and workflow_run_response:
            # Yield router started event
            yield RouterExecutionStartedEvent(
                run_id=workflow_run_response.run_id or "",
                workflow_name=workflow_run_response.workflow_name or "",
                workflow_id=workflow_run_response.workflow_id or "",
                session_id=workflow_run_response.session_id or "",
                step_name=self.name,
                step_index=step_index,
                selected_steps=[getattr(step, "name", f"step_{i}") for i, step in enumerate(steps_to_execute)],
                step_id=router_step_id,
                parent_step_id=parent_step_id,
            )

        if not steps_to_execute:
            # Yield router completed event for empty case
            if stream_events and workflow_run_response:
                yield RouterExecutionCompletedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    selected_steps=[],
                    executed_steps=0,
                    step_results=[],
                    step_id=router_step_id,
                    parent_step_id=parent_step_id,
                )
            return

        for i in range(resume_step_index, len(steps_to_execute)):
            step = steps_to_execute[i]
            if workflow_run_response and workflow_run_response.run_id:
                raise_if_cancelled(workflow_run_response.run_id)
            try:
                step_outputs_for_step = []
                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
                        for event in step.execute_stream(  # type: ignore[union-attr]
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            stream_events=stream_events,
                            stream_executor_events=stream_executor_events,
                            workflow_run_response=workflow_run_response,
                            step_index=step_index,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            run_context=run_context,
                            session_state=session_state,
                            parent_step_id=router_step_id,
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
                    for event in step.execute_stream(  # type: ignore[union-attr]
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        stream_events=stream_events,
                        stream_executor_events=stream_executor_events,
                        workflow_run_response=workflow_run_response,
                        step_index=step_index,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        run_context=run_context,
                        session_state=session_state,
                        parent_step_id=router_step_id,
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

                step_name = getattr(step, "name", f"step_{i}")
                log_debug(f"Router step {step_name} streaming completed")

                # Check for executor HITL pause
                if step_outputs_for_step and getattr(step_outputs_for_step[-1], "is_paused", False):
                    prior_results = all_results[: len(all_results) - len(step_outputs_for_step)]
                    yield self._build_paused_step_output(
                        router_step_id,
                        i,
                        steps_to_execute,
                        current_step_input,
                        router_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_outputs_for_step[-1], "pause_context", None),
                    )
                    return

                if step_outputs_for_step:
                    if len(step_outputs_for_step) == 1:
                        router_step_outputs[step_name] = step_outputs_for_step[0]

                        if step_outputs_for_step[0].stop:
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step[0], router_step_outputs
                        )
                    else:
                        # Use last output
                        router_step_outputs[step_name] = step_outputs_for_step[-1]

                        if any(output.stop for output in step_outputs_for_step):
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step, router_step_outputs
                        )

            except RunCancelledException:
                raise
            except UnresolvableCallableError:
                # A placeholder for an unresolved reference can never succeed:
                # converting it to a failed StepOutput would let the run complete.
                raise
            except Exception as e:
                step_name = getattr(step, "name", f"step_{i}")
                logger.exception(f"Router step {step_name} streaming failed")
                error_output = StepOutput(
                    step_name=step_name,
                    content=f"Step {step_name} failed: {str(e)}",
                    success=False,
                    error=str(e),
                )
                all_results.append(error_output)
                break

        log_debug(f"Router End: {self.name} ({len(all_results)} results)", center=True, symbol="-")

        if stream_events and workflow_run_response:
            # Yield router completed event
            yield RouterExecutionCompletedEvent(
                run_id=workflow_run_response.run_id or "",
                workflow_name=workflow_run_response.workflow_name or "",
                workflow_id=workflow_run_response.workflow_id or "",
                session_id=workflow_run_response.session_id or "",
                step_name=self.name,
                step_index=step_index,
                selected_steps=[getattr(step, "name", f"step_{i}") for i, step in enumerate(steps_to_execute)],
                executed_steps=len(steps_to_execute),
                step_results=all_results,
                step_id=router_step_id,
                parent_step_id=parent_step_id,
            )

        yield StepOutput(
            step_name=self.name,
            step_id=router_step_id,
            step_type=StepType.ROUTER,
            content=f"Router {self.name} completed with {len(all_results)} results",
            success=all(result.success for result in all_results) if all_results else True,
            stop=any(result.stop for result in all_results) if all_results else False,
            steps=all_results,
        )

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
        """Async execute the router and its selected steps with sequential chaining"""
        log_debug(f"Router Start: {self.name}", center=True, symbol="-")

        self._prepare_steps()

        resume_step_index = 0
        resume_child_context: Optional[Dict[str, Any]] = None
        restored_steps: Optional[WorkflowSteps] = None
        if resume_pause_context is not None:
            (
                router_step_id,
                all_results,
                current_step_input,
                router_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
            restored_steps = self._restore_selected_steps(resume_pause_context)
        else:
            router_step_id = str(uuid4())
            all_results = []
            current_step_input = step_input
            router_step_outputs = {}

        # Route to appropriate steps
        if restored_steps is not None:
            steps_to_execute = restored_steps
        elif run_context is not None and run_context.session_state is not None:
            steps_to_execute = await self._aroute_steps(
                step_input, session_state=run_context.session_state, run_context=run_context
            )
        else:
            steps_to_execute = await self._aroute_steps(
                step_input, session_state=session_state, run_context=run_context
            )
        log_debug(f"Router {self.name} selected: {len(steps_to_execute)} steps to execute")

        if not steps_to_execute:
            return StepOutput(
                step_name=self.name,
                step_id=router_step_id,
                step_type=StepType.ROUTER,
                content=f"Router {self.name} completed with 0 results (no steps selected)",
                success=True,
            )

        for i in range(resume_step_index, len(steps_to_execute)):
            step = steps_to_execute[i]
            try:
                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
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
                            resume_pause_context=resume_child_context,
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

                # Check for executor HITL pause
                if isinstance(step_output, StepOutput) and getattr(step_output, "is_paused", False):
                    prior_results = list(all_results)
                    all_results.append(step_output)
                    return self._build_paused_step_output(
                        router_step_id,
                        i,
                        steps_to_execute,
                        current_step_input,
                        router_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_output, "pause_context", None),
                    )

                if isinstance(step_output, list) and step_output and getattr(step_output[-1], "is_paused", False):
                    prior_results = list(all_results)
                    all_results.extend(step_output)
                    return self._build_paused_step_output(
                        router_step_id,
                        i,
                        steps_to_execute,
                        current_step_input,
                        router_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_output[-1], "pause_context", None),
                    )

                # Handle both single StepOutput and List[StepOutput]
                if isinstance(step_output, list):
                    all_results.extend(step_output)
                    if step_output:
                        step_name = getattr(step, "name", f"step_{i}")
                        router_step_outputs[step_name] = step_output[-1]

                        if any(output.stop for output in step_output):
                            logger.info(f"Early termination requested by step {step_name}")
                            break
                else:
                    all_results.append(step_output)
                    step_name = getattr(step, "name", f"step_{i}")
                    router_step_outputs[step_name] = step_output

                    if step_output.stop:
                        logger.info(f"Early termination requested by step {step_name}")
                        break

                step_name = getattr(step, "name", f"step_{i}")
                log_debug(f"Router step {step_name} async completed")

                current_step_input = self._update_step_input_from_outputs(
                    current_step_input, step_output, router_step_outputs
                )

            except RunCancelledException:
                raise
            except UnresolvableCallableError:
                # A placeholder for an unresolved reference can never succeed:
                # converting it to a failed StepOutput would let the run complete.
                raise
            except Exception as e:
                step_name = getattr(step, "name", f"step_{i}")
                logger.exception(f"Router step {step_name} async failed")
                error_output = StepOutput(
                    step_name=step_name,
                    content=f"Step {step_name} failed: {str(e)}",
                    success=False,
                    error=str(e),
                )
                all_results.append(error_output)
                break  # Stop on first error

        log_debug(f"Router End: {self.name} ({len(all_results)} results)", center=True, symbol="-")

        return StepOutput(
            step_name=self.name,
            step_id=router_step_id,
            step_type=StepType.ROUTER,
            content=f"Router {self.name} completed with {len(all_results)} results",
            success=all(result.success for result in all_results) if all_results else True,
            stop=any(result.stop for result in all_results) if all_results else False,
            steps=all_results,
        )

    async def aexecute_stream(
        self,
        step_input: StepInput,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        run_context: Optional[RunContext] = None,
        session_state: Optional[Dict[str, Any]] = None,
        stream_events: bool = False,
        stream_executor_events: bool = True,
        workflow_run_response: Optional[WorkflowRunOutput] = None,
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
        """Async execute the router with streaming support"""
        log_debug(f"Router Start: {self.name}", center=True, symbol="-")

        self._prepare_steps()

        resume_step_index = 0
        resume_child_context: Optional[Dict[str, Any]] = None
        restored_steps: Optional[WorkflowSteps] = None
        if resume_pause_context is not None:
            (
                router_step_id,
                all_results,
                current_step_input,
                router_step_outputs,
                resume_step_index,
                resume_child_context,
            ) = self._restore_pause_state(step_input, resume_pause_context)
            restored_steps = self._restore_selected_steps(resume_pause_context)
        else:
            router_step_id = str(uuid4())
            all_results = []
            current_step_input = step_input
            router_step_outputs = {}

        # Route to appropriate steps
        if restored_steps is not None:
            steps_to_execute = restored_steps
        elif run_context is not None and run_context.session_state is not None:
            steps_to_execute = await self._aroute_steps(
                step_input, session_state=run_context.session_state, run_context=run_context
            )
        else:
            steps_to_execute = await self._aroute_steps(
                step_input, session_state=session_state, run_context=run_context
            )
        log_debug(f"Router {self.name} selected: {len(steps_to_execute)} steps to execute")

        if resume_pause_context is None and stream_events and workflow_run_response:
            # Yield router started event
            yield RouterExecutionStartedEvent(
                run_id=workflow_run_response.run_id or "",
                workflow_name=workflow_run_response.workflow_name or "",
                workflow_id=workflow_run_response.workflow_id or "",
                session_id=workflow_run_response.session_id or "",
                step_name=self.name,
                step_index=step_index,
                selected_steps=[getattr(step, "name", f"step_{i}") for i, step in enumerate(steps_to_execute)],
                step_id=router_step_id,
                parent_step_id=parent_step_id,
            )

        if not steps_to_execute:
            if stream_events and workflow_run_response:
                # Yield router completed event for empty case
                yield RouterExecutionCompletedEvent(
                    run_id=workflow_run_response.run_id or "",
                    workflow_name=workflow_run_response.workflow_name or "",
                    workflow_id=workflow_run_response.workflow_id or "",
                    session_id=workflow_run_response.session_id or "",
                    step_name=self.name,
                    step_index=step_index,
                    selected_steps=[],
                    executed_steps=0,
                    step_results=[],
                    step_id=router_step_id,
                    parent_step_id=parent_step_id,
                )
            return

        for i in range(resume_step_index, len(steps_to_execute)):
            step = steps_to_execute[i]
            if workflow_run_response and workflow_run_response.run_id:
                await araise_if_cancelled(workflow_run_response.run_id)
            try:
                step_outputs_for_step = []

                if i == resume_step_index and resume_pause_context is not None:
                    if resume_child_context is not None:
                        async for event in step.aexecute_stream(  # type: ignore[union-attr]
                            current_step_input,
                            session_id=session_id,
                            user_id=user_id,
                            stream_events=stream_events,
                            stream_executor_events=stream_executor_events,
                            workflow_run_response=workflow_run_response,
                            step_index=step_index,
                            store_executor_outputs=store_executor_outputs,
                            workflow_media_storage=workflow_media_storage,
                            run_context=run_context,
                            session_state=session_state,
                            parent_step_id=router_step_id,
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
                    # Stream step execution - mirroring Loop logic
                    async for event in step.aexecute_stream(  # type: ignore[union-attr]
                        current_step_input,
                        session_id=session_id,
                        user_id=user_id,
                        stream_events=stream_events,
                        stream_executor_events=stream_executor_events,
                        workflow_run_response=workflow_run_response,
                        step_index=step_index,
                        store_executor_outputs=store_executor_outputs,
                        workflow_media_storage=workflow_media_storage,
                        run_context=run_context,
                        session_state=session_state,
                        parent_step_id=router_step_id,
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

                step_name = getattr(step, "name", f"step_{i}")
                log_debug(f"Router step {step_name} async streaming completed")

                # Check for executor HITL pause
                if step_outputs_for_step and getattr(step_outputs_for_step[-1], "is_paused", False):
                    prior_results = all_results[: len(all_results) - len(step_outputs_for_step)]
                    yield self._build_paused_step_output(
                        router_step_id,
                        i,
                        steps_to_execute,
                        current_step_input,
                        router_step_outputs,
                        prior_results,
                        all_results,
                        getattr(step_outputs_for_step[-1], "pause_context", None),
                    )
                    return

                if step_outputs_for_step:
                    if len(step_outputs_for_step) == 1:
                        router_step_outputs[step_name] = step_outputs_for_step[0]

                        if step_outputs_for_step[0].stop:
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step[0], router_step_outputs
                        )
                    else:
                        # Use last output
                        router_step_outputs[step_name] = step_outputs_for_step[-1]

                        if any(output.stop for output in step_outputs_for_step):
                            logger.info(f"Early termination requested by step {step_name}")
                            break

                        current_step_input = self._update_step_input_from_outputs(
                            current_step_input, step_outputs_for_step, router_step_outputs
                        )

            except RunCancelledException:
                raise
            except UnresolvableCallableError:
                # A placeholder for an unresolved reference can never succeed:
                # converting it to a failed StepOutput would let the run complete.
                raise
            except Exception as e:
                step_name = getattr(step, "name", f"step_{i}")
                logger.exception(f"Router step {step_name} async streaming failed")
                error_output = StepOutput(
                    step_name=step_name,
                    content=f"Step {step_name} failed: {str(e)}",
                    success=False,
                    error=str(e),
                )
                all_results.append(error_output)
                break  # Stop on first error

        log_debug(f"Router End: {self.name} ({len(all_results)} results)", center=True, symbol="-")

        if stream_events and workflow_run_response:
            # Yield router completed event
            yield RouterExecutionCompletedEvent(
                run_id=workflow_run_response.run_id or "",
                workflow_name=workflow_run_response.workflow_name or "",
                workflow_id=workflow_run_response.workflow_id or "",
                session_id=workflow_run_response.session_id or "",
                step_name=self.name,
                step_index=step_index,
                selected_steps=[getattr(step, "name", f"step_{i}") for i, step in enumerate(steps_to_execute)],
                executed_steps=len(steps_to_execute),
                step_results=all_results,
                step_id=router_step_id,
                parent_step_id=parent_step_id,
            )

        yield StepOutput(
            step_name=self.name,
            step_id=router_step_id,
            step_type=StepType.ROUTER,
            content=f"Router {self.name} completed with {len(all_results)} results",
            success=all(result.success for result in all_results) if all_results else True,
            error=None,
            stop=any(result.stop for result in all_results) if all_results else False,
            steps=all_results,
        )
