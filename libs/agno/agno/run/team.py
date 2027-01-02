from copy import copy
from dataclasses import asdict, dataclass, field
from enum import Enum
from time import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Union, get_args

from pydantic import BaseModel
from pydantic_core import to_json

from agno.media import Audio, File, Image, Video
from agno.metrics import RunMetrics
from agno.models.message import Citations, Message
from agno.models.response import ToolExecution
from agno.reasoning.step import ReasoningStep
from agno.run.agent import RunEvent, RunOutput, RunOutputEvent, run_output_event_from_dict
from agno.run.base import BaseRunOutputEvent, CancellationStage, MessageReferences, RunErrorCause, RunStatus
from agno.run.requirement import RunRequirement
from agno.utils.log import log_error
from agno.utils.media import (
    reconstruct_audio_list,
    reconstruct_files,
    reconstruct_images,
    reconstruct_response_audio,
    reconstruct_videos,
)
from agno.utils.message import message_input_to_dict

if TYPE_CHECKING:
    from agno.compaction.types import CompactionRecord


@dataclass
class TeamRunInput:
    """Container for the raw input data passed to Agent.run().
    This captures the original input exactly as provided by the user,
    separate from the processed messages that go to the model.
    Attributes:
        input_content: The literal input message/content passed to run()
        images: Images directly passed to run()
        videos: Videos directly passed to run()
        audios: Audio files directly passed to run()
        files: Files directly passed to run()
    """

    input_content: Union[str, List, Dict, Message, BaseModel, List[Message]]
    images: Optional[Sequence[Image]] = None
    videos: Optional[Sequence[Video]] = None
    audios: Optional[Sequence[Audio]] = None
    files: Optional[Sequence[File]] = None

    def input_content_string(self) -> str:
        import json

        if isinstance(self.input_content, (str)):
            return self.input_content
        # Message is a BaseModel, but model_dump_json fails on its media bytes, so it is matched first
        elif isinstance(self.input_content, Message):
            return to_json(message_input_to_dict(self.input_content)).decode("utf-8")
        elif isinstance(self.input_content, BaseModel):
            return self.input_content.model_dump_json(exclude_none=True)
        elif isinstance(self.input_content, list):
            try:
                return json.dumps(self.to_dict().get("input_content"), ensure_ascii=False)
            except Exception:
                return str(self.input_content)
        else:
            return str(self.input_content)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation"""
        result: Dict[str, Any] = {}

        if self.input_content is not None:
            if isinstance(self.input_content, (str)):
                result["input_content"] = self.input_content
            elif isinstance(self.input_content, Message):
                result["input_content"] = message_input_to_dict(self.input_content)
            elif isinstance(self.input_content, BaseModel):
                result["input_content"] = self.input_content.model_dump(exclude_none=True)
            elif isinstance(self.input_content, list):
                serialized_items: List[Any] = []
                for item in self.input_content:
                    if isinstance(item, Message):
                        serialized_items.append(item.to_dict())
                    elif isinstance(item, BaseModel):
                        serialized_items.append(item.model_dump(exclude_none=True))
                    elif isinstance(item, dict):
                        content = dict(item)
                        if content.get("images"):
                            content["images"] = [
                                img.to_dict() if isinstance(img, Image) else img for img in content["images"]
                            ]
                        if content.get("videos"):
                            content["videos"] = [
                                vid.to_dict() if isinstance(vid, Video) else vid for vid in content["videos"]
                            ]
                        if content.get("audios"):
                            content["audios"] = [
                                aud.to_dict() if isinstance(aud, Audio) else aud for aud in content["audios"]
                            ]
                        if content.get("files"):
                            content["files"] = [
                                file.to_dict() if isinstance(file, File) else file for file in content["files"]
                            ]
                        serialized_items.append(content)
                    else:
                        serialized_items.append(item)

                result["input_content"] = serialized_items
            else:
                result["input_content"] = self.input_content

        if self.images:
            result["images"] = [img.to_dict() for img in self.images]
        if self.videos:
            result["videos"] = [vid.to_dict() for vid in self.videos]
        if self.audios:
            result["audios"] = [aud.to_dict() for aud in self.audios]
        if self.files:
            result["files"] = [file.to_dict() for file in self.files]

        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TeamRunInput":
        """Create TeamRunInput from dictionary"""
        images = reconstruct_images(data.get("images"))
        videos = reconstruct_videos(data.get("videos"))
        audios = reconstruct_audio_list(data.get("audios"))
        files = reconstruct_files(data.get("files"))

        return cls(
            input_content=data.get("input_content", ""), images=images, videos=videos, audios=audios, files=files
        )


class TeamRunEvent(str, Enum):
    """Events that can be sent by the run() functions"""

    run_started = "TeamRunStarted"
    run_content = "TeamRunContent"
    run_intermediate_content = "TeamRunIntermediateContent"
    run_content_completed = "TeamRunContentCompleted"
    run_completed = "TeamRunCompleted"
    run_error = "TeamRunError"
    run_cancelled = "TeamRunCancelled"

    pre_hook_started = "TeamPreHookStarted"
    pre_hook_completed = "TeamPreHookCompleted"

    post_hook_started = "TeamPostHookStarted"
    post_hook_completed = "TeamPostHookCompleted"

    tool_call_started = "TeamToolCallStarted"
    tool_call_completed = "TeamToolCallCompleted"
    tool_call_error = "TeamToolCallError"

    reasoning_started = "TeamReasoningStarted"
    reasoning_step = "TeamReasoningStep"
    reasoning_content_delta = "TeamReasoningContentDelta"
    reasoning_completed = "TeamReasoningCompleted"

    memory_update_started = "TeamMemoryUpdateStarted"
    memory_update_completed = "TeamMemoryUpdateCompleted"

    session_summary_started = "TeamSessionSummaryStarted"
    session_summary_completed = "TeamSessionSummaryCompleted"

    parser_model_response_started = "TeamParserModelResponseStarted"
    parser_model_response_completed = "TeamParserModelResponseCompleted"

    output_model_response_started = "TeamOutputModelResponseStarted"
    output_model_response_completed = "TeamOutputModelResponseCompleted"

    model_request_started = "TeamModelRequestStarted"
    model_request_completed = "TeamModelRequestCompleted"

    compression_started = "TeamCompressionStarted"
    compression_completed = "TeamCompressionCompleted"

    compaction_started = "TeamCompactionStarted"
    compaction_completed = "TeamCompactionCompleted"

    followups_started = "TeamFollowupsStarted"
    followups_completed = "TeamFollowupsCompleted"

    run_paused = "TeamRunPaused"
    run_continued = "TeamRunContinued"

    # Task mode events
    task_iteration_started = "TeamTaskIterationStarted"
    task_iteration_completed = "TeamTaskIterationCompleted"
    task_state_updated = "TeamTaskStateUpdated"
    task_created = "TeamTaskCreated"
    task_updated = "TeamTaskUpdated"

    custom_event = "CustomEvent"


@dataclass
class BaseTeamRunEvent(BaseRunOutputEvent):
    created_at: int = field(default_factory=lambda: int(time()))
    event: str = ""
    team_id: str = ""
    team_name: str = ""
    run_id: Optional[str] = None
    parent_run_id: Optional[str] = None
    session_id: Optional[str] = None

    workflow_id: Optional[str] = None
    workflow_run_id: Optional[str] = None  # This is the workflow's run_id
    step_id: Optional[str] = None
    step_name: Optional[str] = None
    step_index: Optional[int] = None
    # Nesting depth: 0 = top-level workflow, 1 = first nested, 2 = nested-in-nested, etc.
    nested_depth: int = 0

    # For backwards compatibility
    content: Optional[Any] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BaseTeamRunEvent":
        member_responses = data.pop("member_responses", None)
        event = super().from_dict(data)

        member_responses_final = []
        for response in member_responses or []:
            if "agent_id" in response:
                run_response_parsed = RunOutput.from_dict(response)
            else:
                run_response_parsed = TeamRunOutput.from_dict(response)  # type: ignore
            member_responses_final.append(run_response_parsed)

        if member_responses_final:
            event.member_responses = member_responses_final

        return event


@dataclass
class RunStartedEvent(BaseTeamRunEvent):
    """Event sent when the run starts"""

    event: str = TeamRunEvent.run_started.value
    model: str = ""
    model_provider: str = ""


@dataclass
class RunContentEvent(BaseTeamRunEvent):
    """Main event for each delta of the RunOutput"""

    event: str = TeamRunEvent.run_content.value
    content: Optional[Any] = None
    content_type: str = "str"
    reasoning_content: Optional[str] = None
    model_provider_data: Optional[Dict[str, Any]] = None
    citations: Optional[Citations] = None
    response_audio: Optional[Audio] = None  # Model audio response
    image: Optional[Image] = None  # Image attached to the response
    references: Optional[List[MessageReferences]] = None
    additional_input: Optional[List[Message]] = None
    reasoning_steps: Optional[List[ReasoningStep]] = None
    reasoning_messages: Optional[List[Message]] = None


@dataclass
class IntermediateRunContentEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.run_intermediate_content.value
    content: Optional[Any] = None
    content_type: str = "str"


@dataclass
class RunContentCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.run_content_completed.value


@dataclass
class RunCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.run_completed.value
    content: Optional[Any] = None
    content_type: str = "str"
    reasoning_content: Optional[str] = None
    citations: Optional[Citations] = None
    model_provider_data: Optional[Dict[str, Any]] = None
    images: Optional[List[Image]] = None  # Images attached to the response
    videos: Optional[List[Video]] = None  # Videos attached to the response
    audio: Optional[List[Audio]] = None  # Audio attached to the response
    files: Optional[List[File]] = None  # Files attached to the response
    response_audio: Optional[Audio] = None  # Model audio response
    references: Optional[List[MessageReferences]] = None
    additional_input: Optional[List[Message]] = None
    reasoning_steps: Optional[List[ReasoningStep]] = None
    reasoning_messages: Optional[List[Message]] = None
    member_responses: List[Union["TeamRunOutput", RunOutput]] = field(default_factory=list)
    metadata: Optional[Dict[str, Any]] = None
    metrics: Optional[RunMetrics] = None
    session_state: Optional[Dict[str, Any]] = None


@dataclass
class RunErrorEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.run_error.value
    content: Optional[str] = None

    # From exceptions
    error_type: Optional[str] = None
    error_id: Optional[str] = None
    additional_data: Optional[Dict[str, Any]] = None


@dataclass
class RunCancelledEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.run_cancelled.value
    reason: Optional[str] = None

    @property
    def is_cancelled(self):
        return True


@dataclass
class RunPausedEvent(BaseTeamRunEvent):
    """Event sent when the team run is paused due to HITL requirements"""

    event: str = TeamRunEvent.run_paused.value
    tools: Optional[List[ToolExecution]] = None
    requirements: Optional[List[RunRequirement]] = None

    @property
    def is_paused(self):
        return True

    @property
    def active_requirements(self) -> List[RunRequirement]:
        if not self.requirements:
            return []
        return [req for req in self.requirements if not req.is_resolved()]

    @property
    def tools_awaiting_external_execution(self):
        return [t for t in self.tools if t.external_execution_required] if self.tools else []

    @property
    def tools_requiring_confirmation(self):
        return [t for t in self.tools if t.requires_confirmation] if self.tools else []

    @property
    def tools_requiring_user_input(self):
        return [t for t in self.tools if t.requires_user_input] if self.tools else []


@dataclass
class RunContinuedEvent(BaseTeamRunEvent):
    """Event sent when a paused team run is continued"""

    event: str = TeamRunEvent.run_continued.value


@dataclass
class PreHookStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.pre_hook_started.value
    pre_hook_name: Optional[str] = None
    run_input: Optional[TeamRunInput] = None


@dataclass
class PreHookCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.pre_hook_completed.value
    pre_hook_name: Optional[str] = None
    run_input: Optional[TeamRunInput] = None


@dataclass
class PostHookStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.post_hook_started.value
    post_hook_name: Optional[str] = None


@dataclass
class PostHookCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.post_hook_completed.value
    post_hook_name: Optional[str] = None


@dataclass
class MemoryUpdateStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.memory_update_started.value


@dataclass
class MemoryUpdateCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.memory_update_completed.value
    memories: Optional[List[Any]] = None


@dataclass
class SessionSummaryStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.session_summary_started.value


@dataclass
class SessionSummaryCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.session_summary_completed.value
    session_summary: Optional[Any] = None


@dataclass
class ReasoningStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.reasoning_started.value


@dataclass
class ReasoningStepEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.reasoning_step.value
    content: Optional[Any] = None
    content_type: str = "str"
    reasoning_content: str = ""


@dataclass
class ReasoningContentDeltaEvent(BaseTeamRunEvent):
    """Event for streaming reasoning content chunks as they arrive."""

    event: str = TeamRunEvent.reasoning_content_delta.value
    reasoning_content: str = ""  # The delta/chunk of reasoning content


@dataclass
class ReasoningCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.reasoning_completed.value
    content: Optional[Any] = None
    content_type: str = "str"


@dataclass
class ToolCallStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.tool_call_started.value
    tool: Optional[ToolExecution] = None


@dataclass
class ToolCallCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.tool_call_completed.value
    tool: Optional[ToolExecution] = None
    content: Optional[Any] = None
    images: Optional[List[Image]] = None  # Images produced by the tool call
    videos: Optional[List[Video]] = None  # Videos produced by the tool call
    audio: Optional[List[Audio]] = None  # Audio produced by the tool call
    files: Optional[List[File]] = None  # Files produced by the tool call


@dataclass
class ToolCallErrorEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.tool_call_error.value
    tool: Optional[ToolExecution] = None
    error: Optional[str] = None


@dataclass
class ParserModelResponseStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.parser_model_response_started.value


@dataclass
class ParserModelResponseCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.parser_model_response_completed.value


@dataclass
class OutputModelResponseStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.output_model_response_started.value


@dataclass
class OutputModelResponseCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.output_model_response_completed.value


@dataclass
class ModelRequestStartedEvent(BaseTeamRunEvent):
    """Event sent when a model request is about to be made"""

    event: str = TeamRunEvent.model_request_started.value
    model: Optional[str] = None
    model_provider: Optional[str] = None


@dataclass
class ModelRequestCompletedEvent(BaseTeamRunEvent):
    """Event sent when a model request has completed"""

    event: str = TeamRunEvent.model_request_completed.value
    model: Optional[str] = None
    model_provider: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    time_to_first_token: Optional[float] = None
    reasoning_tokens: Optional[int] = None
    cache_read_tokens: Optional[int] = None
    cache_write_tokens: Optional[int] = None


@dataclass
class CompressionStartedEvent(BaseTeamRunEvent):
    """Event sent when tool result compression is about to start"""

    event: str = TeamRunEvent.compression_started.value


@dataclass
class CompressionCompletedEvent(BaseTeamRunEvent):
    """Event sent when tool result compression has completed"""

    event: str = TeamRunEvent.compression_completed.value
    tool_results_compressed: Optional[int] = None
    original_size: Optional[int] = None
    compressed_size: Optional[int] = None


@dataclass
class CompactionStartedEvent(BaseTeamRunEvent):
    """Event sent when conversation compaction is about to start"""

    event: str = TeamRunEvent.compaction_started.value


@dataclass
class CompactionCompletedEvent(BaseTeamRunEvent):
    """Event sent when conversation compaction has completed"""

    event: str = TeamRunEvent.compaction_completed.value
    messages_compacted: Optional[int] = None
    tokens_before: Optional[int] = None
    tokens_after: Optional[int] = None
    archived: Optional[bool] = None


@dataclass
class FollowupsStartedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.followups_started.value


@dataclass
class FollowupsCompletedEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.followups_completed.value
    followups: Optional[List[str]] = None


@dataclass
class TaskIterationStartedEvent(BaseTeamRunEvent):
    """Event sent when a task iteration starts in tasks mode"""

    event: str = TeamRunEvent.task_iteration_started.value
    iteration: int = 0
    max_iterations: int = 0


@dataclass
class TaskIterationCompletedEvent(BaseTeamRunEvent):
    """Event sent when a task iteration completes in tasks mode"""

    event: str = TeamRunEvent.task_iteration_completed.value
    iteration: int = 0
    max_iterations: int = 0
    task_summary: Optional[str] = None


@dataclass
class TaskData:
    """Structured task data for frontend rendering"""

    id: str = ""
    title: str = ""
    description: str = ""
    status: str = "pending"  # pending, in_progress, completed, failed, blocked
    assignee: Optional[str] = None
    dependencies: List[str] = field(default_factory=list)
    result: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "status": self.status,
            "assignee": self.assignee,
            "dependencies": self.dependencies,
            "result": self.result,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TaskData":
        return cls(
            id=data.get("id", ""),
            title=data.get("title", ""),
            description=data.get("description", ""),
            status=data.get("status", "pending"),
            assignee=data.get("assignee"),
            dependencies=data.get("dependencies", []),
            result=data.get("result"),
        )


@dataclass
class TaskStateUpdatedEvent(BaseTeamRunEvent):
    """Event sent when the task state is updated in tasks mode.

    Contains the full structured task list for frontend rendering.
    The frontend can use the `tasks` field to render a task list UI
    with checkboxes that update in real-time.
    """

    event: str = TeamRunEvent.task_state_updated.value
    task_summary: Optional[str] = None
    goal_complete: bool = False
    # Full structured task list for frontend rendering
    tasks: List[TaskData] = field(default_factory=list)
    completion_summary: Optional[str] = None


@dataclass
class TaskCreatedEvent(BaseTeamRunEvent):
    """Event sent immediately when a task is created in tasks mode.

    This allows the frontend to show tasks as they are created,
    before waiting for the iteration to complete.
    """

    event: str = TeamRunEvent.task_created.value
    task_id: str = ""
    title: str = ""
    description: str = ""
    assignee: Optional[str] = None
    status: str = "pending"
    dependencies: List[str] = field(default_factory=list)


@dataclass
class TaskUpdatedEvent(BaseTeamRunEvent):
    """Event sent immediately when a task status changes in tasks mode.

    This allows the frontend to update task status in real-time
    (e.g., mark as in_progress when execution starts, completed when done).
    """

    event: str = TeamRunEvent.task_updated.value
    task_id: str = ""
    title: str = ""
    status: str = ""  # pending, in_progress, completed, failed, blocked
    previous_status: Optional[str] = None
    result: Optional[str] = None
    assignee: Optional[str] = None


@dataclass
class CustomEvent(BaseTeamRunEvent):
    event: str = TeamRunEvent.custom_event.value

    def __init__(self, **kwargs):
        # Store arbitrary attributes directly on the instance
        for key, value in kwargs.items():
            setattr(self, key, value)


TeamRunOutputEvent = Union[
    RunStartedEvent,
    RunContentEvent,
    IntermediateRunContentEvent,
    RunContentCompletedEvent,
    RunCompletedEvent,
    RunErrorEvent,
    RunCancelledEvent,
    RunPausedEvent,
    RunContinuedEvent,
    PreHookStartedEvent,
    PreHookCompletedEvent,
    PostHookStartedEvent,
    PostHookCompletedEvent,
    ReasoningStartedEvent,
    ReasoningStepEvent,
    ReasoningContentDeltaEvent,
    ReasoningCompletedEvent,
    MemoryUpdateStartedEvent,
    MemoryUpdateCompletedEvent,
    SessionSummaryStartedEvent,
    SessionSummaryCompletedEvent,
    ToolCallStartedEvent,
    ToolCallCompletedEvent,
    ToolCallErrorEvent,
    ParserModelResponseStartedEvent,
    ParserModelResponseCompletedEvent,
    OutputModelResponseStartedEvent,
    OutputModelResponseCompletedEvent,
    ModelRequestStartedEvent,
    ModelRequestCompletedEvent,
    CompressionStartedEvent,
    CompressionCompletedEvent,
    CompactionStartedEvent,
    CompactionCompletedEvent,
    FollowupsStartedEvent,
    FollowupsCompletedEvent,
    TaskIterationStartedEvent,
    TaskIterationCompletedEvent,
    TaskStateUpdatedEvent,
    TaskCreatedEvent,
    TaskUpdatedEvent,
    CustomEvent,
]

# Cached union members for isinstance checks: rebuilding
# tuple(get_args(TeamRunOutputEvent)) per streamed chunk is measurable on the
# hot event-dispatch path.
TEAM_RUN_OUTPUT_EVENT_TYPES = get_args(TeamRunOutputEvent)

# Map event string to dataclass for team events
TEAM_RUN_EVENT_TYPE_REGISTRY = {
    TeamRunEvent.run_started.value: RunStartedEvent,
    TeamRunEvent.run_content.value: RunContentEvent,
    TeamRunEvent.run_intermediate_content.value: IntermediateRunContentEvent,
    TeamRunEvent.run_content_completed.value: RunContentCompletedEvent,
    TeamRunEvent.run_completed.value: RunCompletedEvent,
    TeamRunEvent.run_error.value: RunErrorEvent,
    TeamRunEvent.run_cancelled.value: RunCancelledEvent,
    TeamRunEvent.run_paused.value: RunPausedEvent,
    TeamRunEvent.run_continued.value: RunContinuedEvent,
    TeamRunEvent.pre_hook_started.value: PreHookStartedEvent,
    TeamRunEvent.pre_hook_completed.value: PreHookCompletedEvent,
    TeamRunEvent.post_hook_started.value: PostHookStartedEvent,
    TeamRunEvent.post_hook_completed.value: PostHookCompletedEvent,
    TeamRunEvent.reasoning_started.value: ReasoningStartedEvent,
    TeamRunEvent.reasoning_step.value: ReasoningStepEvent,
    TeamRunEvent.reasoning_content_delta.value: ReasoningContentDeltaEvent,
    TeamRunEvent.reasoning_completed.value: ReasoningCompletedEvent,
    TeamRunEvent.memory_update_started.value: MemoryUpdateStartedEvent,
    TeamRunEvent.memory_update_completed.value: MemoryUpdateCompletedEvent,
    TeamRunEvent.session_summary_started.value: SessionSummaryStartedEvent,
    TeamRunEvent.session_summary_completed.value: SessionSummaryCompletedEvent,
    TeamRunEvent.tool_call_started.value: ToolCallStartedEvent,
    TeamRunEvent.tool_call_completed.value: ToolCallCompletedEvent,
    TeamRunEvent.tool_call_error.value: ToolCallErrorEvent,
    TeamRunEvent.parser_model_response_started.value: ParserModelResponseStartedEvent,
    TeamRunEvent.parser_model_response_completed.value: ParserModelResponseCompletedEvent,
    TeamRunEvent.output_model_response_started.value: OutputModelResponseStartedEvent,
    TeamRunEvent.output_model_response_completed.value: OutputModelResponseCompletedEvent,
    TeamRunEvent.model_request_started.value: ModelRequestStartedEvent,
    TeamRunEvent.model_request_completed.value: ModelRequestCompletedEvent,
    TeamRunEvent.compression_started.value: CompressionStartedEvent,
    TeamRunEvent.compression_completed.value: CompressionCompletedEvent,
    TeamRunEvent.compaction_started.value: CompactionStartedEvent,
    TeamRunEvent.compaction_completed.value: CompactionCompletedEvent,
    TeamRunEvent.followups_started.value: FollowupsStartedEvent,
    TeamRunEvent.followups_completed.value: FollowupsCompletedEvent,
    TeamRunEvent.task_iteration_started.value: TaskIterationStartedEvent,
    TeamRunEvent.task_iteration_completed.value: TaskIterationCompletedEvent,
    TeamRunEvent.task_state_updated.value: TaskStateUpdatedEvent,
    TeamRunEvent.task_created.value: TaskCreatedEvent,
    TeamRunEvent.task_updated.value: TaskUpdatedEvent,
    TeamRunEvent.custom_event.value: CustomEvent,
}


def team_run_output_event_from_dict(data: dict) -> BaseTeamRunEvent:
    event_type = data.get("event", "")
    if event_type in {e.value for e in RunEvent}:
        return run_output_event_from_dict(data)  # type: ignore
    else:
        event_class = TEAM_RUN_EVENT_TYPE_REGISTRY.get(event_type)
    if not event_class:
        raise ValueError(f"Unknown team event type: {event_type}")
    return event_class.from_dict(data)  # type: ignore


@dataclass
class TeamRunOutput:
    """Response returned by Team.run() functions"""

    run_id: Optional[str] = None
    team_id: Optional[str] = None
    team_name: Optional[str] = None
    session_id: Optional[str] = None
    parent_run_id: Optional[str] = None
    user_id: Optional[str] = None

    # Input media and messages from user
    input: Optional[TeamRunInput] = None

    content: Optional[Any] = None
    content_type: str = "str"

    messages: Optional[List[Message]] = None
    metrics: Optional[RunMetrics] = None
    # What compaction did to the team leader's context in this run, when it ran.
    compaction: Optional["CompactionRecord"] = None
    model: Optional[str] = None
    model_provider: Optional[str] = None

    member_responses: List[Union["TeamRunOutput", RunOutput]] = field(default_factory=list)

    tools: Optional[List[ToolExecution]] = None

    images: Optional[List[Image]] = None  # Images from member runs
    videos: Optional[List[Video]] = None  # Videos from member runs
    audio: Optional[List[Audio]] = None  # Audio from member runs
    files: Optional[List[File]] = None  # Files from member runs

    response_audio: Optional[Audio] = None  # Model audio response

    reasoning_content: Optional[str] = None

    citations: Optional[Citations] = None
    followups: Optional[List[str]] = None
    model_provider_data: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None
    session_state: Optional[Dict[str, Any]] = None

    references: Optional[List[MessageReferences]] = None
    additional_input: Optional[List[Message]] = None
    reasoning_steps: Optional[List[ReasoningStep]] = None
    reasoning_messages: Optional[List[Message]] = None
    created_at: int = field(default_factory=lambda: int(time()))

    events: Optional[List[Union[RunOutputEvent, TeamRunOutputEvent]]] = None

    status: RunStatus = RunStatus.running
    # Queue-attempt generation stamp: set by the queue worker when attempt N
    # claims this run. Terminal writes carry their attempt and are fenced
    # against a NEWER stored value, so a presumed-dead attempt's late write
    # cannot clobber its successor. None outside durable-queue execution.
    queue_attempt: Optional[int] = None
    # For a CANCELLED run, where it was when cancelled (see CancellationStage).
    # None on runs written before the field existed and on shutdown
    # interrupts: consumers treat None as unknown.
    cancellation_stage: Optional[CancellationStage] = None
    # For an ERROR run that AgentOS failed, why (see RunErrorCause). None when the run failed by itself.
    error_cause: Optional[RunErrorCause] = None

    # User control flow (HITL) requirements to continue a run when paused, in order of arrival
    requirements: Optional[list[RunRequirement]] = None

    # Checkpoint coordinate: index into messages at the most recent checkpoint write.
    # Set when checkpoint="tool-batch" (or any future non-default level) persists mid-run state.
    last_checkpoint_at_message_index: Optional[int] = None

    # Fork lineage. Distinct from parent_run_id (which carries workflow-step parentage
    # for team-as-workflow-member); see the corresponding fields on RunOutput.
    forked_from_run_id: Optional[str] = None
    forked_from_message_index: Optional[int] = None

    # Branching lineage: the source session_id this team run was originally
    # created in (set when a session is forked; preserved across nested forks).
    forked_from_session_id: Optional[str] = None

    # Regeneration lineage: the run_id of the immediate predecessor this team
    # run was regenerated from.
    regenerated_from: Optional[str] = None

    # === FOREIGN KEY RELATIONSHIPS ===
    # These fields establish relationships to parent workflow/step structures
    # and should be treated as foreign keys for data integrity
    workflow_step_id: Optional[str] = None  # FK: Points to StepOutput.step_id

    # Transport admission at creation. Missing on historical runs with unknown provenance.
    origin: Optional[str] = None

    @property
    def active_requirements(self) -> list[RunRequirement]:
        if not self.requirements:
            return []
        return [requirement for requirement in self.requirements if not requirement.is_resolved()]

    def raise_for_status(self) -> None:
        """Raise RunStatusError unless this run completed successfully. Inspect the exception's status for pauses or cancellation."""
        if self.status != RunStatus.completed:
            from agno.exceptions import RunStatusError

            raise RunStatusError(self)

    @property
    def is_paused(self):
        return self.status == RunStatus.paused

    @property
    def is_cancelled(self):
        return self.status == RunStatus.cancelled

    # Fields hand-serialized in to_dict below; nulled on a shallow copy before
    # asdict so their (deep, expensive) recursive serialization never runs.
    # member_responses and input are the heaviest: they nest full member run
    # outputs that asdict used to serialize once only to be overwritten.
    _HAND_SERIALIZED_FIELDS = (
        "messages",
        "metrics",
        "compaction",
        "status",
        "tools",
        "metadata",
        "images",
        "videos",
        "audio",
        "files",
        "response_audio",
        "citations",
        "events",
        "additional_input",
        "reasoning_steps",
        "reasoning_messages",
        "references",
        "requirements",
        "followups",
        "member_responses",
        "input",
    )

    def to_dict(self) -> Dict[str, Any]:
        light_copy = copy(self)
        for field_name in self._HAND_SERIALIZED_FIELDS:
            setattr(light_copy, field_name, None)
        if light_copy.content and isinstance(light_copy.content, BaseModel):
            # Re-serialized below via model_dump under the same truthiness
            # condition; asdict would deep-copy it here for nothing
            light_copy.content = None
        _dict = {k: v for k, v in asdict(light_copy).items() if v is not None}
        if self.events is not None:
            _dict["events"] = [e.to_dict() for e in self.events]

        if self.metrics is not None:
            _dict["metrics"] = self.metrics.to_dict() if isinstance(self.metrics, RunMetrics) else self.metrics

        if self.compaction is not None:
            _dict["compaction"] = self.compaction.to_dict() if hasattr(self.compaction, "to_dict") else self.compaction

        if self.status is not None:
            _dict["status"] = self.status.value if isinstance(self.status, RunStatus) else self.status

        if self.cancellation_stage is not None:
            _dict["cancellation_stage"] = getattr(self.cancellation_stage, "value", self.cancellation_stage)

        if self.error_cause is not None:
            _dict["error_cause"] = getattr(self.error_cause, "value", self.error_cause)

        if self.messages is not None:
            _dict["messages"] = [m.to_dict() for m in self.messages]

        if self.metadata is not None:
            _dict["metadata"] = self.metadata

        if self.additional_input is not None:
            _dict["additional_input"] = [m.to_dict() for m in self.additional_input]

        if self.reasoning_messages is not None:
            _dict["reasoning_messages"] = [m.to_dict() for m in self.reasoning_messages]

        if self.reasoning_steps is not None:
            _dict["reasoning_steps"] = [rs.model_dump() for rs in self.reasoning_steps]

        if self.references is not None:
            _dict["references"] = [r.model_dump() for r in self.references]

        if self.followups is not None:
            _dict["followups"] = self.followups

        if self.images is not None:
            _dict["images"] = [img.to_dict() if isinstance(img, Image) else img for img in self.images]

        if self.videos is not None:
            _dict["videos"] = [vid.to_dict() if isinstance(vid, Video) else vid for vid in self.videos]

        if self.audio is not None:
            _dict["audio"] = [aud.to_dict() if isinstance(aud, Audio) else aud for aud in self.audio]

        if self.files is not None:
            _dict["files"] = [file.to_dict() if isinstance(file, File) else file for file in self.files]

        if self.response_audio is not None:
            if isinstance(self.response_audio, Audio):
                _dict["response_audio"] = self.response_audio.to_dict()
            else:
                _dict["response_audio"] = self.response_audio

        # An empty list still serializes as [] (the field defaults to [], and
        # consumers of the serialized form have always seen the key present)
        if self.member_responses is not None:
            _dict["member_responses"] = [
                response.to_dict() if hasattr(response, "to_dict") else response for response in self.member_responses
            ]

        if self.citations is not None:
            if isinstance(self.citations, Citations):
                _dict["citations"] = self.citations.model_dump(exclude_none=True)
            else:
                _dict["citations"] = self.citations

        if self.content and isinstance(self.content, BaseModel):
            _dict["content"] = self.content.model_dump(exclude_none=True, mode="json")

        if self.requirements is not None:
            _dict["requirements"] = [req.to_dict() if hasattr(req, "to_dict") else req for req in self.requirements]

        if self.tools is not None:
            _dict["tools"] = []
            for tool in self.tools:
                if isinstance(tool, ToolExecution):
                    _dict["tools"].append(tool.to_dict())
                else:
                    _dict["tools"].append(tool)

        if self.input is not None:
            _dict["input"] = self.input.to_dict()

        return _dict

    def to_json(self, separators=(", ", ": "), indent: Optional[int] = 2) -> str:
        import json

        try:
            _dict = self.to_dict()
        except Exception as e:
            log_error(f"Failed to convert response to json: {str(e)}")
            raise

        if indent is None:
            return json.dumps(_dict, separators=separators)
        else:
            return json.dumps(_dict, indent=indent, separators=separators)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TeamRunOutput":
        events = data.pop("events", None)
        final_events = []
        for event in events or []:
            if "agent_id" in event:
                # Use the factory from response.py for agent events
                from agno.run.agent import run_output_event_from_dict

                event = run_output_event_from_dict(event)
            else:
                event = team_run_output_event_from_dict(event)
            final_events.append(event)
        events = final_events

        messages = data.pop("messages", None)
        messages = [Message.from_dict(message) for message in messages] if messages else None

        member_responses = data.pop("member_responses", [])
        parsed_member_responses: List[Union["TeamRunOutput", RunOutput]] = []
        if member_responses:
            for response in member_responses:
                if "agent_id" in response:
                    parsed_member_responses.append(RunOutput.from_dict(response))
                else:
                    parsed_member_responses.append(cls.from_dict(response))

        additional_input = data.pop("additional_input", None)
        if additional_input is not None:
            additional_input = [Message.from_dict(message) for message in additional_input]

        reasoning_steps = data.pop("reasoning_steps", None)
        if reasoning_steps is not None:
            reasoning_steps = [ReasoningStep.model_validate(step) for step in reasoning_steps]

        reasoning_messages = data.pop("reasoning_messages", None)
        if reasoning_messages is not None:
            reasoning_messages = [Message.from_dict(message) for message in reasoning_messages]

        references = data.pop("references", None)
        if references is not None:
            references = [MessageReferences.model_validate(reference) for reference in references]

        images = reconstruct_images(data.pop("images", []))
        videos = reconstruct_videos(data.pop("videos", []))
        audio = reconstruct_audio_list(data.pop("audio", []))
        files = reconstruct_files(data.pop("files", []))

        tools = data.pop("tools", [])
        tools = [ToolExecution.from_dict(tool) for tool in tools] if tools else None

        requirements_data = data.pop("requirements", None)
        requirements = None
        if requirements_data is not None:
            requirements = [RunRequirement.from_dict(r) if isinstance(r, dict) else r for r in requirements_data]

        response_audio = reconstruct_response_audio(data.pop("response_audio", None))

        input_data = data.pop("input", None)
        input_obj = None
        if input_data:
            input_obj = TeamRunInput.from_dict(input_data)

        metrics = data.pop("metrics", None)
        metrics = RunMetrics.from_dict(metrics) if metrics else None

        compaction = data.pop("compaction", None)
        if compaction and isinstance(compaction, dict):
            from agno.compaction.types import CompactionRecord

            compaction = CompactionRecord.from_dict(compaction)

        citations = data.pop("citations", None)
        citations = Citations.model_validate(citations) if citations else None

        # Filter data to only include fields that are actually defined in the TeamRunOutput dataclass
        from dataclasses import fields

        if "cancellation_stage" in data:
            data["cancellation_stage"] = CancellationStage.coerce(data["cancellation_stage"])
        if "error_cause" in data:
            data["error_cause"] = RunErrorCause.coerce(data["error_cause"])
        # Stored runs carry the status as its string value; readers expect the enum, so a value
        # that is not one of ours is left as is rather than rejected.
        if isinstance(data.get("status"), str):
            try:
                data["status"] = RunStatus(data["status"])
            except ValueError:
                pass

        supported_fields = {f.name for f in fields(cls)}
        filtered_data = {k: v for k, v in data.items() if k in supported_fields}

        return cls(
            messages=messages,
            metrics=metrics,
            compaction=compaction or None,
            member_responses=parsed_member_responses,
            additional_input=additional_input,
            reasoning_steps=reasoning_steps,
            reasoning_messages=reasoning_messages,
            references=references,
            images=images,
            videos=videos,
            audio=audio,
            files=files,
            response_audio=response_audio,
            input=input_obj,
            citations=citations,
            tools=tools,
            requirements=requirements,
            events=events,
            **filtered_data,
        )

    def get_content_as_string(self, **kwargs) -> str:
        import json

        from pydantic import BaseModel

        if isinstance(self.content, str):
            return self.content
        elif isinstance(self.content, BaseModel):
            return self.content.model_dump_json(exclude_none=True, **kwargs)
        else:
            kwargs.setdefault("ensure_ascii", False)
            return json.dumps(self.content, **kwargs)

    def _include_member_metrics(self) -> None:
        """Fold completed members into the leader once, before storage may strip the children."""
        from agno.metrics import accumulate_eval_metrics

        if not self.member_responses or self.status == RunStatus.paused:
            return
        self.metrics = self.metrics or RunMetrics()
        seen = set(self.metrics.member_run_ids or [])
        for member in self.member_responses:
            if member.run_id and member.run_id in seen:
                continue
            if isinstance(member, TeamRunOutput):
                member._include_member_metrics()
            if member.run_id:
                seen.add(member.run_id)
            if member.metrics:
                seen.update(member.metrics.member_run_ids or [])
            accumulate_eval_metrics(member.metrics or RunMetrics(unpriced_calls=1), self.metrics, prefix="member")
        self.metrics.member_run_ids = sorted(seen)

    def add_member_run(self, run_response: Union["TeamRunOutput", RunOutput]) -> None:
        self.member_responses.append(run_response)
        if run_response.images is not None:
            if self.images is None:
                self.images = []
            self.images.extend(run_response.images)
        if run_response.videos is not None:
            if self.videos is None:
                self.videos = []
            self.videos.extend(run_response.videos)
        if run_response.audio is not None:
            if self.audio is None:
                self.audio = []
            self.audio.extend(run_response.audio)
        if run_response.files is not None:
            if self.files is None:
                self.files = []
            self.files.extend(run_response.files)
