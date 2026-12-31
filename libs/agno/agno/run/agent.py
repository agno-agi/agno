from copy import copy
from dataclasses import asdict, dataclass, field
from enum import Enum
from time import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Union, get_args

from pydantic import BaseModel, Field
from pydantic_core import to_json

from agno.media import Audio, File, Image, Video
from agno.metrics import RunMetrics
from agno.models.message import Citations, Message
from agno.models.response import ToolExecution
from agno.reasoning.step import ReasoningStep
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
    from agno.session.summary import SessionSummary


class Followups(BaseModel):
    """Followup prompts generated after the main response."""

    suggestions: List[str] = Field(
        ...,
        description="Short action-oriented followup prompts (5-10 words each)",
    )


@dataclass
class RunInput:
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
    def from_dict(cls, data: Dict[str, Any]) -> "RunInput":
        """Create RunInput from dictionary"""
        images = reconstruct_images(data.get("images"))
        videos = reconstruct_videos(data.get("videos"))
        audios = reconstruct_audio_list(data.get("audios"))
        files = reconstruct_files(data.get("files"))

        return cls(
            input_content=data.get("input_content", ""), images=images, videos=videos, audios=audios, files=files
        )


class RunEvent(str, Enum):
    """Events that can be sent by the run() functions"""

    run_started = "RunStarted"
    run_content = "RunContent"
    run_content_completed = "RunContentCompleted"
    run_intermediate_content = "RunIntermediateContent"
    run_completed = "RunCompleted"
    run_error = "RunError"
    run_cancelled = "RunCancelled"

    run_paused = "RunPaused"
    run_continued = "RunContinued"
    run_steered = "RunSteered"

    pre_hook_started = "PreHookStarted"
    pre_hook_completed = "PreHookCompleted"

    post_hook_started = "PostHookStarted"
    post_hook_completed = "PostHookCompleted"

    tool_call_started = "ToolCallStarted"
    tool_call_completed = "ToolCallCompleted"
    tool_call_error = "ToolCallError"
    tool_call_updated = "ToolCallUpdated"

    reasoning_started = "ReasoningStarted"
    reasoning_step = "ReasoningStep"
    reasoning_content_delta = "ReasoningContentDelta"
    reasoning_completed = "ReasoningCompleted"

    memory_update_started = "MemoryUpdateStarted"
    memory_update_completed = "MemoryUpdateCompleted"

    session_summary_started = "SessionSummaryStarted"
    session_summary_completed = "SessionSummaryCompleted"

    parser_model_response_started = "ParserModelResponseStarted"
    parser_model_response_completed = "ParserModelResponseCompleted"

    output_model_response_started = "OutputModelResponseStarted"
    output_model_response_completed = "OutputModelResponseCompleted"

    model_request_started = "ModelRequestStarted"
    model_request_completed = "ModelRequestCompleted"

    compression_started = "CompressionStarted"
    compression_completed = "CompressionCompleted"

    compaction_started = "CompactionStarted"
    compaction_completed = "CompactionCompleted"

    followups_started = "FollowupsStarted"
    followups_completed = "FollowupsCompleted"

    custom_event = "CustomEvent"


@dataclass
class BaseAgentRunEvent(BaseRunOutputEvent):
    created_at: int = field(default_factory=lambda: int(time()))
    event: str = ""
    agent_id: str = ""
    agent_name: str = ""
    run_id: Optional[str] = None
    parent_run_id: Optional[str] = None
    session_id: Optional[str] = None

    # Step context for workflow execution
    workflow_id: Optional[str] = None
    workflow_run_id: Optional[str] = None
    step_id: Optional[str] = None
    step_name: Optional[str] = None
    step_index: Optional[int] = None
    # Nesting depth: 0 = top-level workflow, 1 = first nested, 2 = nested-in-nested, etc.
    nested_depth: int = 0
    tools: Optional[List[ToolExecution]] = None

    # For backwards compatibility
    content: Optional[Any] = None

    @property
    def tools_requiring_confirmation(self):
        return [t for t in self.tools if t.requires_confirmation] if self.tools else []

    @property
    def tools_requiring_user_input(self):
        return [t for t in self.tools if t.requires_user_input] if self.tools else []

    @property
    def tools_awaiting_external_execution(self):
        return [t for t in self.tools if t.external_execution_required] if self.tools else []


@dataclass
class RunStartedEvent(BaseAgentRunEvent):
    """Event sent when the run starts"""

    event: str = RunEvent.run_started.value
    model: str = ""
    model_provider: str = ""


@dataclass
class RunContentEvent(BaseAgentRunEvent):
    """Main event for each delta of the RunOutput"""

    event: str = RunEvent.run_content.value
    content: Optional[Any] = None
    workflow_agent: bool = (
        False  # Used by consumers of the events to distinguish between workflow agent and regular agent
    )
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
class RunContentCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.run_content_completed.value


@dataclass
class IntermediateRunContentEvent(BaseAgentRunEvent):
    event: str = RunEvent.run_intermediate_content.value
    content: Optional[Any] = None
    content_type: str = "str"


@dataclass
class RunCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.run_completed.value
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
    metadata: Optional[Dict[str, Any]] = None
    metrics: Optional[RunMetrics] = None
    session_state: Optional[Dict[str, Any]] = None
    decisions: Optional[Dict[str, Any]] = None


@dataclass
class RunPausedEvent(BaseAgentRunEvent):
    # An external agent's (Claude Code, Codex) native permission request or question: owner, digest and
    # native context, carried from a sandbox runtime to the host so the paused run can record it.
    external_agent_request: Optional[Dict[str, Any]] = None
    content: Optional[Any] = None
    event: str = RunEvent.run_paused.value
    tools: Optional[List[ToolExecution]] = None
    requirements: Optional[List[RunRequirement]] = None

    @property
    def is_paused(self):
        return True

    @property
    def active_requirements(self) -> List[RunRequirement]:
        if not self.requirements:
            return []
        return [requirement for requirement in self.requirements if not requirement.is_resolved()]


@dataclass
class RunContinuedEvent(BaseAgentRunEvent):
    # The external agent's permission request or question this continuation answered.
    external_agent_request_id: Optional[str] = None
    event: str = RunEvent.run_continued.value


@dataclass
class RunSteeredEvent(BaseAgentRunEvent):
    """A message sent to the run while it executed was taken in. ``content`` is the message."""

    event: str = RunEvent.run_steered.value
    # The id the steer was accepted under; also the id of the user message it became.
    steer_id: Optional[str] = None
    # True when the steer was sent to stop the run instead of waiting for its tool batch.
    interrupt: bool = False


@dataclass
class RunErrorEvent(BaseAgentRunEvent):
    event: str = RunEvent.run_error.value
    content: Optional[str] = None

    # From exceptions
    error_type: Optional[str] = None
    error_id: Optional[str] = None
    additional_data: Optional[Dict[str, Any]] = None


@dataclass
class RunCancelledEvent(BaseAgentRunEvent):
    event: str = RunEvent.run_cancelled.value
    reason: Optional[str] = None

    @property
    def is_cancelled(self):
        return True


@dataclass
class PreHookStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.pre_hook_started.value
    pre_hook_name: Optional[str] = None
    run_input: Optional[RunInput] = None


@dataclass
class PreHookCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.pre_hook_completed.value
    pre_hook_name: Optional[str] = None
    run_input: Optional[RunInput] = None


@dataclass
class PostHookStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.post_hook_started.value
    post_hook_name: Optional[str] = None


@dataclass
class PostHookCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.post_hook_completed.value
    post_hook_name: Optional[str] = None


@dataclass
class MemoryUpdateStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.memory_update_started.value


@dataclass
class MemoryUpdateCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.memory_update_completed.value
    memories: Optional[List[Any]] = None


@dataclass
class SessionSummaryStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.session_summary_started.value


@dataclass
class SessionSummaryCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.session_summary_completed.value
    session_summary: Optional["SessionSummary"] = None


@dataclass
class ReasoningStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.reasoning_started.value


@dataclass
class ReasoningStepEvent(BaseAgentRunEvent):
    event: str = RunEvent.reasoning_step.value
    content: Optional[Any] = None
    content_type: str = "str"
    reasoning_content: str = ""


@dataclass
class ReasoningContentDeltaEvent(BaseAgentRunEvent):
    """Event for streaming reasoning content chunks as they arrive."""

    event: str = RunEvent.reasoning_content_delta.value
    reasoning_content: str = ""  # The delta/chunk of reasoning content


@dataclass
class ReasoningCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.reasoning_completed.value
    content: Optional[Any] = None
    content_type: str = "str"


@dataclass
class ToolCallStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.tool_call_started.value
    tool: Optional[ToolExecution] = None


@dataclass
class ToolCallCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.tool_call_completed.value
    tool: Optional[ToolExecution] = None
    content: Optional[Any] = None
    images: Optional[List[Image]] = None  # Images produced by the tool call
    videos: Optional[List[Video]] = None  # Videos produced by the tool call
    audio: Optional[List[Audio]] = None  # Audio produced by the tool call
    files: Optional[List[File]] = None  # Files produced by the tool call


@dataclass
class ToolCallErrorEvent(BaseAgentRunEvent):
    event: str = RunEvent.tool_call_error.value
    tool: Optional[ToolExecution] = None
    error: Optional[str] = None


@dataclass
class ToolCallUpdatedEvent(BaseAgentRunEvent):
    """A running tool call reported its progress, in ``tool.progress``: see ``agno.tools.report_tool_progress``.

    An MCP task call reports its task's status as progress, with the task's details in ``tool.mcp_task``.
    """

    event: str = RunEvent.tool_call_updated.value
    tool: Optional[ToolExecution] = None


@dataclass
class ParserModelResponseStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.parser_model_response_started.value


@dataclass
class ParserModelResponseCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.parser_model_response_completed.value


@dataclass
class OutputModelResponseStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.output_model_response_started.value


@dataclass
class OutputModelResponseCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.output_model_response_completed.value


@dataclass
class ModelRequestStartedEvent(BaseAgentRunEvent):
    """Event sent when a model request is about to be made"""

    event: str = RunEvent.model_request_started.value
    model: Optional[str] = None
    model_provider: Optional[str] = None


@dataclass
class ModelRequestCompletedEvent(BaseAgentRunEvent):
    """Event sent when a model request has completed"""

    event: str = RunEvent.model_request_completed.value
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
class CompressionStartedEvent(BaseAgentRunEvent):
    """Event sent when tool result compression is about to start"""

    event: str = RunEvent.compression_started.value


@dataclass
class CompressionCompletedEvent(BaseAgentRunEvent):
    """Event sent when tool result compression has completed"""

    event: str = RunEvent.compression_completed.value
    tool_results_compressed: Optional[int] = None
    original_size: Optional[int] = None
    compressed_size: Optional[int] = None


@dataclass
class CompactionStartedEvent(BaseAgentRunEvent):
    """Event sent when conversation compaction is about to start"""

    event: str = RunEvent.compaction_started.value


@dataclass
class CompactionCompletedEvent(BaseAgentRunEvent):
    """Event sent when conversation compaction has completed"""

    event: str = RunEvent.compaction_completed.value
    messages_compacted: Optional[int] = None
    tokens_before: Optional[int] = None
    tokens_after: Optional[int] = None
    archived: Optional[bool] = None


@dataclass
class FollowupsStartedEvent(BaseAgentRunEvent):
    event: str = RunEvent.followups_started.value


@dataclass
class FollowupsCompletedEvent(BaseAgentRunEvent):
    event: str = RunEvent.followups_completed.value
    followups: Optional[List[str]] = None


@dataclass
class CustomEvent(BaseAgentRunEvent):
    event: str = RunEvent.custom_event.value
    # tool_call_id for ToolExecution
    tool_call_id: Optional[str] = None

    def __init__(self, **kwargs):
        # Store arbitrary attributes directly on the instance
        for key, value in kwargs.items():
            setattr(self, key, value)


RunOutputEvent = Union[
    RunStartedEvent,
    RunContentEvent,
    IntermediateRunContentEvent,
    RunContentCompletedEvent,
    RunCompletedEvent,
    RunErrorEvent,
    RunCancelledEvent,
    RunPausedEvent,
    RunContinuedEvent,
    RunSteeredEvent,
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
    ToolCallUpdatedEvent,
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
    CustomEvent,
]

# Cached union members for isinstance checks: rebuilding
# tuple(get_args(RunOutputEvent)) per streamed chunk is measurable on the hot
# event-dispatch path.
RUN_OUTPUT_EVENT_TYPES = get_args(RunOutputEvent)


# Map event string to dataclass
RUN_EVENT_TYPE_REGISTRY = {
    RunEvent.run_started.value: RunStartedEvent,
    RunEvent.run_content.value: RunContentEvent,
    RunEvent.run_content_completed.value: RunContentCompletedEvent,
    RunEvent.run_intermediate_content.value: IntermediateRunContentEvent,
    RunEvent.run_completed.value: RunCompletedEvent,
    RunEvent.run_error.value: RunErrorEvent,
    RunEvent.run_cancelled.value: RunCancelledEvent,
    RunEvent.run_paused.value: RunPausedEvent,
    RunEvent.run_continued.value: RunContinuedEvent,
    RunEvent.run_steered.value: RunSteeredEvent,
    RunEvent.pre_hook_started.value: PreHookStartedEvent,
    RunEvent.pre_hook_completed.value: PreHookCompletedEvent,
    RunEvent.post_hook_started.value: PostHookStartedEvent,
    RunEvent.post_hook_completed.value: PostHookCompletedEvent,
    RunEvent.reasoning_started.value: ReasoningStartedEvent,
    RunEvent.reasoning_step.value: ReasoningStepEvent,
    RunEvent.reasoning_content_delta.value: ReasoningContentDeltaEvent,
    RunEvent.reasoning_completed.value: ReasoningCompletedEvent,
    RunEvent.memory_update_started.value: MemoryUpdateStartedEvent,
    RunEvent.memory_update_completed.value: MemoryUpdateCompletedEvent,
    RunEvent.session_summary_started.value: SessionSummaryStartedEvent,
    RunEvent.session_summary_completed.value: SessionSummaryCompletedEvent,
    RunEvent.tool_call_started.value: ToolCallStartedEvent,
    RunEvent.tool_call_completed.value: ToolCallCompletedEvent,
    RunEvent.tool_call_error.value: ToolCallErrorEvent,
    RunEvent.tool_call_updated.value: ToolCallUpdatedEvent,
    RunEvent.parser_model_response_started.value: ParserModelResponseStartedEvent,
    RunEvent.parser_model_response_completed.value: ParserModelResponseCompletedEvent,
    RunEvent.output_model_response_started.value: OutputModelResponseStartedEvent,
    RunEvent.output_model_response_completed.value: OutputModelResponseCompletedEvent,
    RunEvent.model_request_started.value: ModelRequestStartedEvent,
    RunEvent.model_request_completed.value: ModelRequestCompletedEvent,
    RunEvent.compression_started.value: CompressionStartedEvent,
    RunEvent.compression_completed.value: CompressionCompletedEvent,
    RunEvent.compaction_started.value: CompactionStartedEvent,
    RunEvent.compaction_completed.value: CompactionCompletedEvent,
    RunEvent.followups_started.value: FollowupsStartedEvent,
    RunEvent.followups_completed.value: FollowupsCompletedEvent,
    RunEvent.custom_event.value: CustomEvent,
}


def run_output_event_from_dict(data: dict) -> BaseRunOutputEvent:
    event_type = data.get("event", "")
    cls = RUN_EVENT_TYPE_REGISTRY.get(event_type)
    if not cls:
        raise ValueError(f"Unknown event type: {event_type}")
    return cls.from_dict(data)  # type: ignore


@dataclass
class RunOutput:
    """Response returned by Agent.run() or Workflow.run() functions"""

    run_id: Optional[str] = None
    agent_id: Optional[str] = None
    agent_name: Optional[str] = None
    session_id: Optional[str] = None
    parent_run_id: Optional[str] = None
    workflow_id: Optional[str] = None
    user_id: Optional[str] = None

    # Input media and messages from user
    input: Optional[RunInput] = None

    content: Optional[Any] = None
    content_type: str = "str"

    reasoning_content: Optional[str] = None
    reasoning_steps: Optional[List[ReasoningStep]] = None
    reasoning_messages: Optional[List[Message]] = None

    model_provider_data: Optional[Dict[str, Any]] = None

    model: Optional[str] = None
    model_provider: Optional[str] = None
    messages: Optional[List[Message]] = None
    metrics: Optional[RunMetrics] = None
    # What compaction did to this run's context, when it ran.
    compaction: Optional["CompactionRecord"] = None
    additional_input: Optional[List[Message]] = None

    tools: Optional[List[ToolExecution]] = None

    images: Optional[List[Image]] = None  # Images attached to the response
    videos: Optional[List[Video]] = None  # Videos attached to the response
    audio: Optional[List[Audio]] = None  # Audio attached to the response
    files: Optional[List[File]] = None  # Files attached to the response
    response_audio: Optional[Audio] = None  # Model audio response

    citations: Optional[Citations] = None
    references: Optional[List[MessageReferences]] = None

    followups: Optional[List[str]] = None

    # Per-field answers with probabilities, set when the agent's model is a decision model
    decisions: Optional[Dict[str, Any]] = None

    metadata: Optional[Dict[str, Any]] = None
    session_state: Optional[Dict[str, Any]] = None

    created_at: int = field(default_factory=lambda: int(time()))

    events: Optional[List[RunOutputEvent]] = None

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

    # Fork lineage. Distinct from parent_run_id (which carries team-member / workflow-step
    # parentage).
    forked_from_run_id: Optional[str] = None
    forked_from_message_index: Optional[int] = None

    # Branching lineage: the source session_id this run was originally created in
    # (set when a session is forked; preserved across nested forks).
    forked_from_session_id: Optional[str] = None

    # Regeneration lineage: the run_id of the immediate predecessor this run was
    # regenerated from. Walk the chain via repeated lookups if you need full history.
    regenerated_from: Optional[str] = None

    # === FOREIGN KEY RELATIONSHIPS ===
    # These fields establish relationships to parent workflow/step structures
    # and should be treated as foreign keys for data integrity
    workflow_step_id: Optional[str] = None  # FK: Points to StepOutput.step_id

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

    @property
    def tools_requiring_confirmation(self):
        return [t for t in self.tools if t.requires_confirmation] if self.tools else []

    @property
    def tools_requiring_user_input(self):
        return [t for t in self.tools if t.requires_user_input] if self.tools else []

    @property
    def tools_awaiting_external_execution(self):
        return [t for t in self.tools if t.external_execution_required] if self.tools else []

    # Fields hand-serialized in to_dict below; nulled on a shallow copy before
    # asdict so their (deep, expensive) recursive serialization never runs.
    _HAND_SERIALIZED_FIELDS = (
        "messages",
        "metrics",
        "compaction",
        "tools",
        "metadata",
        "images",
        "videos",
        "audio",
        "files",
        "response_audio",
        "input",
        "citations",
        "events",
        "additional_input",
        "reasoning_steps",
        "reasoning_messages",
        "references",
        "requirements",
        "followups",
        "decisions",
    )

    def to_dict(self) -> Dict[str, Any]:
        # Serialize a shallow copy with the hand-serialized fields nulled:
        # asdict would otherwise deep-serialize them (messages, events, media)
        # only for the dict comprehension to throw that work away.
        light_copy = copy(self)
        for field_name in self._HAND_SERIALIZED_FIELDS:
            setattr(light_copy, field_name, None)
        if light_copy.content and isinstance(light_copy.content, BaseModel):
            # Re-serialized below via model_dump under the same truthiness
            # condition; asdict would deep-copy it here for nothing
            light_copy.content = None
        _dict = {k: v for k, v in asdict(light_copy).items() if v is not None}

        if self.metrics is not None:
            _dict["metrics"] = self.metrics.to_dict() if isinstance(self.metrics, RunMetrics) else self.metrics

        if self.compaction is not None:
            _dict["compaction"] = self.compaction.to_dict() if hasattr(self.compaction, "to_dict") else self.compaction

        if self.events is not None:
            _dict["events"] = [e.to_dict() for e in self.events]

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

        if self.decisions is not None:
            from agno.models.decision.types import answers_to_dict

            _dict["decisions"] = answers_to_dict(self.decisions)

        if self.images is not None:
            _dict["images"] = []
            for img in self.images:
                if isinstance(img, Image):
                    _dict["images"].append(img.to_dict())
                else:
                    _dict["images"].append(img)

        if self.videos is not None:
            _dict["videos"] = []
            for vid in self.videos:
                if isinstance(vid, Video):
                    _dict["videos"].append(vid.to_dict())
                else:
                    _dict["videos"].append(vid)

        if self.audio is not None:
            _dict["audio"] = []
            for aud in self.audio:
                if isinstance(aud, Audio):
                    _dict["audio"].append(aud.to_dict())
                else:
                    _dict["audio"].append(aud)

        if self.files is not None:
            _dict["files"] = []
            for file in self.files:
                if isinstance(file, File):
                    _dict["files"].append(file.to_dict())
                else:
                    _dict["files"].append(file)

        if self.response_audio is not None:
            if isinstance(self.response_audio, Audio):
                _dict["response_audio"] = self.response_audio.to_dict()
            else:
                _dict["response_audio"] = self.response_audio

        if self.citations is not None:
            if isinstance(self.citations, Citations):
                _dict["citations"] = self.citations.model_dump(exclude_none=True)
            else:
                _dict["citations"] = self.citations

        if self.content and isinstance(self.content, BaseModel):
            _dict["content"] = self.content.model_dump(exclude_none=True, mode="json")

        if self.tools is not None:
            _dict["tools"] = []
            for tool in self.tools:
                if isinstance(tool, ToolExecution):
                    _dict["tools"].append(tool.to_dict())
                else:
                    _dict["tools"].append(tool)

        if self.requirements is not None:
            _dict["requirements"] = [req.to_dict() if hasattr(req, "to_dict") else req for req in self.requirements]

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
    def from_dict(cls, data: Dict[str, Any]) -> "RunOutput":
        if "run" in data:
            data = data.pop("run")

        events = data.pop("events", None)
        final_events = []
        for event in events or []:
            if "agent_id" in event:
                event = run_output_event_from_dict(event)
            else:
                # Use the factory from response.py for agent events
                from agno.run.team import team_run_output_event_from_dict

                event = team_run_output_event_from_dict(event)
            final_events.append(event)
        events = final_events

        messages = data.pop("messages", None)
        messages = [Message.from_dict(message) for message in messages] if messages else None

        citations = data.pop("citations", None)
        citations = Citations.model_validate(citations) if citations else None

        tools = data.pop("tools", [])
        tools = [ToolExecution.from_dict(tool) for tool in tools] if tools else None

        # Handle requirements
        requirements_data = data.pop("requirements", None)
        requirements: Optional[List[RunRequirement]] = None
        if requirements_data is not None:
            requirements_list: List[RunRequirement] = []
            for item in requirements_data:
                if isinstance(item, RunRequirement):
                    requirements_list.append(item)
                elif isinstance(item, dict):
                    requirements_list.append(RunRequirement.from_dict(item))
            requirements = requirements_list if requirements_list else None

        images = reconstruct_images(data.pop("images", []))
        videos = reconstruct_videos(data.pop("videos", []))
        audio = reconstruct_audio_list(data.pop("audio", []))
        files = reconstruct_files(data.pop("files", []))
        response_audio = reconstruct_response_audio(data.pop("response_audio", None))

        input_data = data.pop("input", None)
        input_obj = None
        if input_data:
            input_obj = RunInput.from_dict(input_data)

        metrics = data.pop("metrics", None)
        metrics = RunMetrics.from_dict(metrics) if metrics else None

        compaction = data.pop("compaction", None)
        if compaction:
            from agno.compaction.types import CompactionRecord

            compaction = CompactionRecord.from_dict(compaction)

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

        decisions = data.pop("decisions", None)
        if decisions is not None:
            from agno.models.decision.types import answers_from_dict

            decisions = answers_from_dict(decisions)

        # Filter data to only include fields that are actually defined in the RunOutput dataclass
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
            compaction=compaction,
            citations=citations,
            tools=tools,
            images=images,
            audio=audio,
            videos=videos,
            files=files,
            response_audio=response_audio,
            input=input_obj,
            events=events,
            additional_input=additional_input,
            reasoning_steps=reasoning_steps,
            reasoning_messages=reasoning_messages,
            references=references,
            requirements=requirements,
            decisions=decisions,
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
