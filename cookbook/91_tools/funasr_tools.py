"""
Transcribe a local recording with FunASR
========================================

Install agno, torch, torchaudio and funasr. Run this script with the path to
a recording. The first run downloads the model weights. No API key is needed
for local transcription.

Add --agent to let an agent call the same tool. This requires openai and
OPENAI_API_KEY and sends the transcript to the language model.
"""

from argparse import ArgumentParser
from pathlib import Path

from agno.tools.funasr import FunASRTools


def main() -> None:
    parser = ArgumentParser(
        description="Transcribe a local recording using SenseVoiceSmall."
    )
    parser.add_argument("recording", type=Path)
    parser.add_argument(
        "--agent", action="store_true", help="Send tool results to OpenAI"
    )
    args = parser.parse_args()

    if not args.recording.is_file():
        parser.error("Provide the path to an audio file.")

    tools = FunASRTools(
        base_dir=args.recording.parent, enable_read_files_in_base_dir=False
    )
    if not args.agent:
        print(tools.transcribe(args.recording.name))
        return

    from agno.agent import Agent
    from agno.models.openai import OpenAIResponses

    # Give the agent access only to the recording selected on the command line.
    def transcribe_recording() -> str:
        """Transcribe the selected recording and return its text."""
        return tools.transcribe(args.recording.name)

    agent = Agent(
        model=OpenAIResponses(id="gpt-5.5"),
        tools=[transcribe_recording],
        instructions="Use transcribe_recording on the selected recording and return its text.",
    )
    agent.print_response("Transcribe the selected recording.", stream=True)


if __name__ == "__main__":
    main()
