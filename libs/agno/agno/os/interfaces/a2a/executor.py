from functools import partial
from typing import Any, AsyncIterator, List, Optional, Set, Union

try:
    from a2a.helpers import get_data_parts, new_task, new_text_part
    from a2a.server.agent_execution import AgentExecutor, RequestContext
    from a2a.server.events import EventQueue
    from a2a.server.tasks import TaskUpdater
    from a2a.types import InternalError, InvalidParamsError, Task, TaskState
    from a2a.types import Message as A2AMessage
except ImportError as e:
    raise ImportError("`a2a-sdk` 1.x not installed. Please install it with `pip install -U 'agno[a2a]'`") from e


from agno.agent import Agent, RemoteAgent
from agno.agent.protocol import AgentProtocol
from agno.agents.base import BaseExternalAgent
from agno.exceptions import RunNotFoundError
from agno.os.interfaces.a2a.auth import resolve_a2a_user_id
from agno.os.interfaces.a2a.streaming import stream_run_events_to_task
from agno.os.interfaces.a2a.task_store import A2ATaskStore
from agno.os.interfaces.a2a.utils import (
    map_a2a_message_to_run_input,
    map_paused_run_to_parts,
    send_run_output_to_task,
)
from agno.os.middleware.user_scope import caller_is_admin
from agno.os.utils import await_stored_run, get_agent_by_id, get_team_by_id, get_workflow_by_id
from agno.run.background import (
    TERMINAL_RUN_EVENT_TYPES,
    map_background_stream_to_run_events,
    terminal_run_event_from_run_output,
)
from agno.team import RemoteTeam, Team
from agno.utils.common import restore_integers
from agno.utils.log import log_error
from agno.workflow import RemoteWorkflow, Workflow

# Mirrors the ``BaseExternalAgent.hitl_timeout`` default, which bounds the same wait for Slack's native runs
_STORED_RUN_TIMEOUT_SECONDS = 900.0


def _get_requirement_ids(data_parts: List[Any]) -> Set[str]:
    """Get the ids of the requirements carried by the data parts of a pause or continue message."""
    requirement_ids: Set[str] = set()
    for data in data_parts:
        if not isinstance(data, dict):
            continue
        for requirement in (data.get("requirements") or []) + (data.get("step_requirements") or []):
            if not isinstance(requirement, dict):
                continue
            # A tool requirement is known by its tool call, as it is for the run routes: a
            # client that rebuilds the requirement from the tool gives it a new id
            tool_execution = requirement.get("tool_execution")
            tool_call_id = tool_execution.get("tool_call_id") if isinstance(tool_execution, dict) else None
            requirement_ids.add(str(tool_call_id or requirement.get("id") or requirement.get("step_id")))
    return requirement_ids


async def _stored_run_event(entity: Any, run_id: str, session_id: str) -> Any:
    """Get the event for how a background run ended, read from its stored run once it completes, pauses or fails."""
    run_output = await await_stored_run(
        partial(entity.aget_run_output, run_id=run_id, session_id=session_id),
        run_id,
        _STORED_RUN_TIMEOUT_SECONDS,
        getattr(getattr(entity, "sandbox", None), "execution_timeout", None),
    )
    if run_output is None:
        raise ValueError("Background run is no longer available")
    return terminal_run_event_from_run_output(run_output)


async def _end_with_stored_run(
    event_stream: AsyncIterator[Any], entity: Any, run_id: str, session_id: str
) -> AsyncIterator[Any]:
    """End the stream of a background run with its stored run when the stream stops before the run finishes."""
    is_finished = False
    async for event in event_stream:
        if getattr(event, "run_id", None) == run_id and isinstance(event, TERMINAL_RUN_EVENT_TYPES):
            is_finished = True
        yield event

    if not is_finished:
        yield await _stored_run_event(entity, run_id, session_id)


class A2AExecutor(AgentExecutor):
    """Runs one Agno Agent, Team or Workflow for the A2A server, turning its run events into A2A task events."""

    def __init__(
        self,
        entity_type: str,
        entity_id: str,
        agents: Optional[List[Union[Agent, RemoteAgent, AgentProtocol]]] = None,
        teams: Optional[List[Union[Team, RemoteTeam]]] = None,
        workflows: Optional[List[Union[Workflow, RemoteWorkflow]]] = None,
        task_store: Optional[A2ATaskStore] = None,
    ):
        self.entity_type = entity_type
        self.entity_id = entity_id
        self.task_store = task_store
        self.agents = agents
        self.teams = teams
        self.workflows = workflows

    def _get_entity(self) -> Any:
        """Get a fresh copy of the entity to run, as the run routes do per request."""
        entity: Any = None
        if self.entity_type == "agent":
            entity = get_agent_by_id(self.entity_id, self.agents, create_fresh=True)
        elif self.entity_type == "team":
            entity = get_team_by_id(self.entity_id, self.teams, create_fresh=True)
        elif self.entity_type == "workflow":
            entity = get_workflow_by_id(self.entity_id, self.workflows, create_fresh=True)
        if not entity:
            raise InternalError(message=f"{self.entity_type.capitalize()} not found")
        return entity

    def _runs_in_background(self, entity: Any) -> bool:
        """Whether the entity is run as a background run, which stores the run before it starts."""
        # A workflow gives its background run an id of its own, so the run could not be found by the task id
        if not isinstance(entity, (Agent, Team, BaseExternalAgent)):
            return False
        return getattr(entity, "db", None) is not None

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        if context.message is None or context.task_id is None or context.context_id is None:
            raise InvalidParamsError(message="A message is required")
        request = context.call_context.state.get("request")

        # 1. Get the entity to run
        entity = self._get_entity()

        # 2. Map the request to our run_input and run variables
        try:
            run_input = map_a2a_message_to_run_input(context.message)
        except ValueError as e:
            raise InvalidParamsError(message=str(e))
        # A2A must not take run identity from the client: X-User-ID / metadata.userId is
        # honoured for attribution only when the caller is anonymous (see resolve_run_user_id).
        user_id = None
        if request is not None:
            client_uid = str(context.message.metadata["userId"]) if "userId" in context.message.metadata else None
            user_id = resolve_a2a_user_id(request, client_uid)

        # 3. Continue the paused run if the message names an existing task
        # The task keeps the context it was created with: a message that names only the task
        # gets a new context id from the A2A server, which is not the session of the run.
        current_task = context.current_task
        if current_task is not None:
            # An admin may continue another user's task: the run is continued as its owner, whose session holds it
            if request is not None and caller_is_admin(request) and self.task_store is not None:
                run_output = await self.task_store.get_run(current_task.id)
                if run_output is not None:
                    user_id = run_output.user_id
            updater = TaskUpdater(event_queue, current_task.id, current_task.context_id)
            await self._continue_task(entity, context.message, updater, current_task, user_id)
            return

        # 4. Create the task
        # The task shares its id with the Agno run, and its context with the session
        task = new_task(context.task_id, context.context_id, TaskState.TASK_STATE_SUBMITTED, history=[context.message])
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)

        # A background run is stored as soon as it starts, before the A2A server has saved the task
        if self.task_store is not None:
            self.task_store.expect_task(context.task_id)
        await event_queue.enqueue_event(task)

        # 5. Run the entity and stream its events into the task
        try:
            # An entity that stores its runs is run as a background run. The run is stored before
            # it starts, so the task can be read from any replica, and it outlives the request.
            if self._runs_in_background(entity):
                event_stream = _end_with_stored_run(
                    map_background_stream_to_run_events(
                        entity.arun(
                            input=run_input.input_content,
                            images=run_input.images,
                            videos=run_input.videos,
                            audio=run_input.audios,
                            files=run_input.files,
                            session_id=context.context_id,
                            user_id=user_id,
                            run_id=context.task_id,
                            stream=True,
                            stream_events=True,
                            background=True,
                        ),
                        entity,
                        run_id=context.task_id,
                        session_id=context.context_id,
                    ),
                    entity,
                    run_id=context.task_id,
                    session_id=context.context_id,
                )
            elif self.entity_type == "workflow":
                event_stream = entity.arun(
                    input=run_input.input_content,
                    images=list(run_input.images) if run_input.images else None,
                    videos=list(run_input.videos) if run_input.videos else None,
                    audio=list(run_input.audios) if run_input.audios else None,
                    files=list(run_input.files) if run_input.files else None,
                    session_id=context.context_id,
                    user_id=user_id,
                    run_id=context.task_id,
                    stream=True,
                    stream_events=True,
                )
            elif isinstance(entity, (RemoteAgent, RemoteTeam)):
                # The run lives on the remote, which assigns its own run id
                event_stream = entity.arun(
                    input=run_input.input_content,
                    images=run_input.images,
                    videos=run_input.videos,
                    audio=run_input.audios,
                    files=run_input.files,
                    session_id=context.context_id,
                    user_id=user_id,
                    stream=True,
                    stream_events=True,
                )
            else:
                event_stream = entity.arun(
                    input=run_input.input_content,
                    images=run_input.images,
                    videos=run_input.videos,
                    audio=run_input.audios,
                    files=run_input.files,
                    session_id=context.context_id,
                    user_id=user_id,
                    run_id=context.task_id,
                    stream=True,
                    stream_events=True,
                )

            paused_event = await stream_run_events_to_task(event_stream, updater, user_id=user_id)

            # A paused run leaves the task waiting for input. The requirements are read from
            # the stored run, which holds them for every kind of pause.
            if paused_event is not None:
                paused_run = None
                if hasattr(entity, "aget_run_output"):
                    paused_run = await entity.aget_run_output(run_id=context.task_id, session_id=context.context_id)
                await updater.update_status(
                    TaskState.TASK_STATE_INPUT_REQUIRED,
                    message=updater.new_agent_message(parts=map_paused_run_to_parts(paused_run or paused_event)),
                    metadata={"agno_event_type": "workflow_paused" if self.entity_type == "workflow" else "run_paused"},
                )

        # Handle any critical error
        except Exception as e:
            log_error(f"Error running entity: {str(e)}")
            # A fresh updater: the failed update may have marked this one terminal before its event went out
            failed_updater = TaskUpdater(event_queue, context.task_id, context.context_id)
            await failed_updater.failed(
                message=failed_updater.new_agent_message(parts=[new_text_part(f"Error: {str(e)}")])
            )

    async def _continue_task(
        self, entity: Any, message: A2AMessage, updater: TaskUpdater, current_task: Task, user_id: Optional[str]
    ) -> None:
        """Continue the paused run of a task with the requirements the client resolved."""

        # Only a task waiting for input takes another message. A run that is still going
        # must not be started a second time under the same run id.
        if current_task.status.state != TaskState.TASK_STATE_INPUT_REQUIRED:
            return
        paused_event_type = "workflow_paused" if self.entity_type == "workflow" else "run_paused"

        # The client sends the requirements back the way the pause sent them
        requirements = None
        # Sent with the requirements to resume a run whose continuation stopped (its worker died)
        recover = False
        for data in get_data_parts(message.parts):
            if isinstance(data, dict):
                requirements = data.get("requirements") or data.get("step_requirements") or requirements
                recover = recover or data.get("recover") is True
        pending_data = get_data_parts(current_task.status.message.parts)

        # Without resolved requirements there is nothing to continue with: the task keeps waiting
        if not requirements:
            await updater.update_status(
                TaskState.TASK_STATE_INPUT_REQUIRED,
                message=current_task.status.message if current_task.status.HasField("message") else None,
                metadata={"agno_event_type": paused_event_type},
            )
            return

        # Requirements that are malformed, or that the task does not wait on, are refused, so a
        # stray payload cannot settle the run
        is_valid = isinstance(requirements, list) and all(isinstance(requirement, dict) for requirement in requirements)
        if not is_valid or not _get_requirement_ids([{"requirements": requirements}]) <= _get_requirement_ids(
            pending_data
        ):
            parts = [new_text_part("Error: the requirements sent are not the ones this task waits on")]
            parts.extend(part for part in current_task.status.message.parts if part.HasField("data"))
            await updater.update_status(
                TaskState.TASK_STATE_INPUT_REQUIRED,
                message=updater.new_agent_message(parts=parts),
                metadata={"agno_event_type": paused_event_type},
            )
            return

        try:
            from agno.os.services.runs import continue_paused_run

            run_output = await continue_paused_run(
                entity,
                run_id=current_task.id,
                session_id=current_task.context_id,
                user_id=user_id,
                requirements=restore_integers(requirements),
                recover=recover,
            )
            await send_run_output_to_task(run_output, updater, user_id=user_id)

        # A continue that is refused leaves the run paused, so the task keeps waiting
        except Exception as e:
            log_error(f"Error continuing entity: {str(e)}")
            # A run of an entity without a database is not stored, so it cannot be continued anywhere:
            # the task ends instead of waiting for good
            if isinstance(e, RunNotFoundError) and getattr(entity, "db", None) is None:
                await updater.failed(message=updater.new_agent_message(parts=[new_text_part(f"Error: {str(e)}")]))
                return
            from agno.os.services.runs import RunContinuationStale

            text = str(e)
            if isinstance(e, RunContinuationStale):
                # The service's wording names the MCP argument: over A2A it rides on the data part
                text = (
                    "The run's continuation stopped responding, so its worker likely stopped. Send the requirements "
                    'again with "recover": true in the same data part to resume it: a tool it already ran may run again.'
                )
            parts = [new_text_part(f"Error: {text}")]
            if current_task.status.HasField("message"):
                parts.extend(part for part in current_task.status.message.parts if part.HasField("data"))
            await updater.update_status(
                TaskState.TASK_STATE_INPUT_REQUIRED,
                message=updater.new_agent_message(parts=parts),
                metadata={"agno_event_type": paused_event_type},
            )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        if context.task_id is None or context.context_id is None:
            raise InvalidParamsError(message="Task ID is required")

        entity = self._get_entity()

        # cancel_run always stores cancellation intent (even for not-yet-registered runs
        # in cancel-before-start scenarios). The shared service also tombstones a
        # still-queued durable ticket first (parity with the REST cancel routes) - intent
        # alone does not stop a job no task is executing yet.
        from agno.os.services.runs import cancel_component_run

        await cancel_component_run(entity, context.task_id)

        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel(message=updater.new_agent_message(parts=[new_text_part("Run was cancelled")]))
