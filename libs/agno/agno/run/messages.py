from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence

from agno.models.message import Message


@dataclass
class RunMessages:
    """Container for messages used in an Agent run.

    Attributes:
        messages: List of all messages to send to the model
        system_message: The system message for this run
        user_message: The user message for this run
        extra_messages: Extra messages added after the system and user messages
        run_input_messages: Messages given as the run input in list form, when no user_message is built
        context_messages: Messages the model reads that are neither the run's input nor its response:
            reasoning, and what a continued run produced before it stopped
        events: Events raised while assembling these messages, for the caller
            to emit. Assembly is not a generator, so anything worth streaming
            (compaction, for one) is collected here instead of yielded.
    """

    messages: List[Message] = field(default_factory=list)
    system_message: Optional[Message] = None
    user_message: Optional[Message] = None
    extra_messages: Optional[List[Message]] = None
    run_input_messages: Optional[List[Message]] = None
    context_messages: Optional[List[Message]] = None
    events: List[Any] = field(default_factory=list)

    def get_input_messages(self) -> List[Message]:
        """Get the input messages for the model."""
        input_messages = []
        if self.system_message is not None:
            input_messages.append(self.system_message)
        if self.user_message is not None:
            input_messages.append(self.user_message)
        if self.extra_messages is not None:
            input_messages.extend(self.extra_messages)
        return input_messages

    def add_context_message(self, message: Message) -> None:
        """Add a message the model reads as context, like reasoning. It is not part of the run's response."""
        self.messages.append(message)
        if self.context_messages is None:
            self.context_messages = []
        self.context_messages.append(message)

    def get_response_messages(self) -> List[Message]:
        """Get the messages this run produced: everything after its input, history and context."""
        input_ids = {id(m) for m in self.get_input_messages()}
        input_ids.update(id(m) for m in self.run_input_messages or [])
        input_ids.update(id(m) for m in self.context_messages or [])
        start = 0
        for index, message in enumerate(self.messages):
            if message.from_history or id(message) in input_ids:
                start = index + 1
        return self.messages[start:]

    def get_content(self, default: Any = None, include_shown: bool = True) -> Any:
        """Get the run's content from the messages it produced, or default when no model call added a message."""
        response_messages = self.get_response_messages()
        if not any(message.role == "assistant" for message in response_messages):
            return default
        return get_run_content(response_messages, include_shown=include_shown)


def get_run_content(messages: Sequence[Message], include_shown: bool = True) -> Optional[str]:
    """Derive a run's content from the messages it produced.

    The content is the last non-empty text the model wrote. Text written before a tool call stays
    in its own assistant message. What tools marked show_result showed the user is kept, in message
    order, unless include_shown is False, which gives the answer alone for parsing.
    Returns None when the messages hold neither.
    """
    answer_index: Optional[int] = None
    for index, message in enumerate(messages):
        # A message a tool attached to stop the run is not the model's answer
        if message.role == "assistant" and not message.stop_after_tool_call and message.get_content_string().strip():
            answer_index = index

    parts: List[str] = []
    for index, message in enumerate(messages):
        if index == answer_index:
            parts.append(message.get_content_string())
        elif include_shown and message.show_result:
            shown = message.shown_content if message.shown_content is not None else message.content
            if shown is not None:
                parts.append(shown if isinstance(shown, str) else message.get_content_string())
    return "".join(parts) if parts else None
