"""Transcribe a local recording or create an illustration with OpenAITools."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

from agno.tools.openai import OpenAITools

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument(
        "--audio", type=Path, help="A short speech recording to send to OpenAI"
    )
    task.add_argument("--image", action="store_true", help="Generate one illustration")
    args = parser.parse_args()

    if args.audio is not None:
        if not args.audio.is_file():
            parser.error("Choose an existing speech recording.")
        tools = OpenAITools(
            enable_image_generation=False, enable_speech_generation=False
        )
        transcript = tools.transcribe_audio(str(args.audio))
        if not transcript or transcript.startswith("Failed to transcribe audio:"):
            raise SystemExit(transcript or "No transcript returned.")
        print(transcript)
    else:
        tools = OpenAITools(enable_transcription=False, enable_speech_generation=False)
        result = tools.generate_image(
            "A red bicycle leaning against a brick wall, in watercolor."
        )
        if not result.images or not result.images[0].content:
            raise SystemExit(result.content or "No image returned.")
        with NamedTemporaryFile(suffix=".png", delete=False) as output:
            output.write(result.images[0].content)
        print("Image saved to", output.name)
