"""Switch Replicate models to request either an image or a video."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["image", "video", "hunyuan"], nargs="?", default="image"
    )
    mode = parser.parse_args().mode
    if not getenv("OPENAI_API_KEY") or not getenv("REPLICATE_API_TOKEN"):
        parser.error("Set OPENAI_API_KEY and REPLICATE_API_TOKEN.")

    from agno.tools.replicate import ReplicateTools

    models = {
        "image": "luma/photon-flash",
        "video": "minimax/video-01",
        "hunyuan": "tencent/hunyuan-video:847dfa8b01e739637fc76f480ede0c1d76408e1d694b830b5dfb8e547bf98405",
    }
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            ReplicateTools(
                # Use the same token as the Replicate SDK.
                api_key=getenv("REPLICATE_API_TOKEN"),
                model=models[mode],
                stop_after_tool_call_tools=["generate_media"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
        send_media_to_model=False,
    )
    subject = "an image" if mode == "image" else "a video"
    response = agent.run(f"Generate {subject} of a horse crossing the desert at dawn.")
    response.raise_for_status()
    results = response.images if mode == "image" else response.videos
    if not results or not results[0].url:
        raise SystemExit(
            "Replicate returned no matching URL. Check the model and output type."
        )
    print(results[0].url)
