"""Transcribe a selected speech recording without letting the model choose a file."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.tools import tool


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "recording", nargs="?", type=Path, help="A local WAV or MP3 file."
    )
    recording = parser.parse_args().recording or (
        Path(__file__).resolve().parents[2]
        / "11_knowledge/testing_resources/agno_description.wav"
    )
    if (
        not recording.is_file()
        or not recording.stat().st_size
        or recording.suffix.lower() not in {".wav", ".mp3"}
    ):
        parser.error("Provide an existing, nonempty WAV or MP3 recording.")

    from agno.tools.openai import OpenAITools

    transcriber = OpenAITools(
        transcription_model="whisper-1",
        enable_image_generation=False,
        enable_speech_generation=False,
    )

    # The model can request a transcript without choosing a path on this machine.
    @tool(stop_after_tool_call=True)
    def transcribe_recording() -> str:
        """Return the transcript of the recording selected by the user."""
        return transcriber.transcribe_audio(str(recording))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[transcribe_recording],
        tool_choice="required",
        tool_call_limit=1,
    )
    result = agent.run("Transcribe the selected recording.")
    result.raise_for_status()
    if (
        not result.tools
        or result.tools[0].tool_call_error
        or not result.content
        or result.content.startswith("Failed to transcribe audio:")
    ):
        raise RuntimeError(
            "Transcription failed. Check the file and provider settings."
        )
    print(result.content)


if __name__ == "__main__":
    main()
