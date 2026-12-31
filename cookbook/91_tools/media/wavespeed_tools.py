"""Request a WaveSpeed image or video of the same lighthouse."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent
from agno.tools import tool
from agno.tools.function import ToolResult

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--video", action="store_true", help="Use Seedance instead of Seedream"
    )
    args = parser.parse_args()
    if not getenv("OPENAI_API_KEY") or not getenv("WAVESPEED_API_KEY"):
        parser.error("Set OPENAI_API_KEY and WAVESPEED_API_KEY.")

    from agno.tools.wavespeed import WaveSpeedTools

    wavespeed = WaveSpeedTools(
        image_model="bytedance/seedream-v5.0-pro",
        video_model="bytedance/seedance-2.5/text-to-video",
    )

    @tool(stop_after_tool_call=True)
    def make_scene(agent: Agent, prompt: str) -> ToolResult:
        """Use the caller's selected WaveSpeed model to render a scene."""
        if args.video:
            return wavespeed.generate_video(agent, prompt)
        return wavespeed.generate_image(agent, prompt)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[make_scene],
        tool_choice="required",
        tool_call_limit=1,
        send_media_to_model=False,
    )
    subject = "a video" if args.video else "an image"
    response = agent.run(f"Generate {subject} of waves breaking below a lighthouse.")
    response.raise_for_status()
    results = response.videos if args.video else response.images
    if not results or not results[0].url:
        raise SystemExit(
            "WaveSpeed returned no matching URL. Check the task before retrying."
        )
    print(results[0].url)
