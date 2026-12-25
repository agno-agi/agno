"""Choose one AI/ML API tool for an illustration, speech, video or transcription."""

from argparse import ArgumentParser
from mimetypes import guess_extension
from os import getenv
from pathlib import Path
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.aimlapi import AIMLAPI
from agno.tools.models.aimlapi import AIMLAPITools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument("--image", action="store_true", help="Illustrate a lighthouse.")
    task.add_argument("--speech", action="store_true", help="Read a short notice.")
    task.add_argument("--video", action="store_true", help="Create a four-second clip.")
    task.add_argument(
        "--transcribe", type=Path, help="Send a local recording for transcription."
    )
    args = parser.parse_args()
    if not getenv("AIMLAPI_API_KEY"):
        parser.error("Set AIMLAPI_API_KEY before running this example.")

    if args.transcribe is not None:
        # Only the caller chooses which recording to send.
        recording = args.transcribe.resolve()
        if not recording.is_file():
            parser.error("Choose an existing recording.")
        transcriber = AIMLAPITools(
            base_dir=recording.parent,
            enable_generate_image=False,
            enable_generate_speech=False,
            enable_generate_video=False,
        )
        transcript = transcriber.transcribe_audio(recording.name)
        if not transcript or transcript.startswith("Failed to transcribe audio:"):
            raise SystemExit(
                "No transcript returned. Check the recording and API access."
            )
        print(transcript)
    else:
        if args.image:
            tool_name = "generate_image"
            prompt = "Illustrate a lighthouse on a rocky coast at dawn."
        elif args.speech:
            tool_name = "generate_speech"
            prompt = "Read this aloud: The workshop starts at noon."
        else:
            tool_name = "generate_video"
            prompt = "Make a short video of a paper boat drifting on a calm pond."

        tools = AIMLAPITools(
            # Save the tool output directly without a second chat request.
            stop_after_tool_call_tools=[tool_name],
            enable_generate_image=args.image,
            enable_generate_speech=args.speech,
            enable_generate_video=args.video,
            enable_transcribe_audio=False,
            video_duration=4,
            video_resolution="480p",
        )
        agent = Agent(
            model=AIMLAPI(),
            tools=[tools],
            tool_call_limit=1,
            send_media_to_model=False,
            instructions="Use the available tool once to fulfill the request.",
        )
        response = agent.run(prompt)
        response.raise_for_status()
        artifacts = response.images or response.audio or response.videos
        item = artifacts[0] if artifacts else None
        if item is None or not item.content:
            raise SystemExit(
                "No media returned. Check tool access and the model response."
            )

        suffix = guess_extension(item.mime_type or "") or ".bin"
        with NamedTemporaryFile(suffix=suffix, delete=False) as output:
            output.write(item.content)
        print("Saved to", output.name)
