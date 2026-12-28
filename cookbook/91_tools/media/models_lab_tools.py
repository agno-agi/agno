"""Request a ModelsLab video, image or sound effect and inspect the returned URL."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent
from agno.models.response import FileType

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "format", nargs="?", choices=["mp4", "png", "wav"], default="mp4"
    )
    args = parser.parse_args()
    if not getenv("OPENAI_API_KEY") or not getenv("MODELS_LAB_API_KEY"):
        parser.error("Set OPENAI_API_KEY and MODELS_LAB_API_KEY.")

    from agno.tools.models_labs import ModelsLabTools

    prompts = {
        "mp4": "Generate a video of a wave rolling over a pebble beach.",
        "png": "Generate an image of a pebble beach at sunset.",
        "wav": "Generate a sound effect of waves washing over pebbles.",
    }
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            ModelsLabTools(
                file_type=FileType(args.format),
                width=1024 if args.format == "png" else 512,
                height=1024 if args.format == "png" else 512,
                stop_after_tool_call_tools=["generate_media"],
            )
        ],
        send_media_to_model=False,
        tool_choice="required",
        tool_call_limit=1,
    )
    response = agent.run(prompts[args.format])
    response.raise_for_status()
    artifacts = {"mp4": response.videos, "png": response.images, "wav": response.audio}
    results = artifacts[args.format]
    if not results or not results[0].url:
        raise SystemExit("No ModelsLab URL. Check the job before retrying.")
    print("URL (may still be processing):", results[0].url)
    if response.videos and response.videos[0].eta not in (None, "None"):
        print("Estimated wait in seconds:", response.videos[0].eta)
