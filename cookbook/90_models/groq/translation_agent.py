"""Translate a local recording into English with Groq and print the text."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools import tool

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, help="Audio file to send to Groq")
    recording = parser.parse_args().recording
    if not recording.is_file():
        parser.error("Choose an existing audio file.")

    from agno.tools.models.groq import GroqTools

    groq = GroqTools()

    # Bind the recording here so the model cannot choose another file or URL.
    @tool(stop_after_tool_call=True)
    def translate_recording() -> str:
        """Translate the selected recording into English."""
        return groq.translate_audio(str(recording))

    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", parallel_tool_calls=False),
        tools=[translate_recording],
        tool_choice="required",
    )
    run = agent.run("Translate my recording into English.")
    run.raise_for_status()

    if not run.tools or run.tools[0].tool_call_error:
        raise RuntimeError("The translation tool did not complete.")
    translation = run.tools[0].result
    if not translation or translation.startswith("Failed to translate audio source"):
        raise RuntimeError("Groq returned no translation.")
    print(translation)
