"""Watch a GPT Image tool call and count the images in the completed run."""

from agno.agent import Agent
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunErrorEvent,
    ToolCallCompletedEvent,
    ToolCallErrorEvent,
    ToolCallStartedEvent,
)

if __name__ == "__main__":
    from agno.tools.openai import OpenAITools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            OpenAITools(
                enable_transcription=False,
                enable_speech_generation=False,
                stop_after_tool_call_tools=["generate_image"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
        send_media_to_model=False,
    )

    events = agent.run(
        "Illustrate a yellow cat curled up on a blue blanket.",
        stream=True,
        stream_events=True,
    )
    for event in events:
        if isinstance(event, ToolCallStartedEvent) and event.tool:
            print("Started", event.tool.tool_name)
        elif isinstance(event, ToolCallCompletedEvent):
            print("Images returned by the tool:", len(event.images or []))
        elif isinstance(event, (RunErrorEvent, RunCancelledEvent, ToolCallErrorEvent)):
            raise SystemExit(f"Image request stopped: {event.event}")
        elif isinstance(event, RunCompletedEvent):
            if not event.images:
                raise SystemExit("The run completed without an image.")
            print("Images in the completed run:", len(event.images))
            break
    else:
        raise SystemExit("The stream ended before the run completed.")
