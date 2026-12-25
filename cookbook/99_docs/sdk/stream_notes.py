"""Print the tool name before streaming the meeting summary."""

from agno.run.agent import RunContentEvent, RunErrorEvent, ToolCallStartedEvent
from meeting_notes import meeting_notes

if __name__ == "__main__":
    for event in meeting_notes.run(
        "Summarize meeting api-42.", stream=True, stream_events=True
    ):
        if isinstance(event, ToolCallStartedEvent) and event.tool:
            print("Calling", event.tool.tool_name)
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "The summary failed.")
    print()
