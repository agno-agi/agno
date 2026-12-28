"""Print the Luma video URL for a text prompt or public keyframes."""

from argparse import ArgumentParser
from functools import partial
from os import getenv
from urllib.parse import urlsplit

from agno.agent import Agent
from agno.tools import tool
from agno.tools.function import ToolResult

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--start", help="Public HTTPS image URL to share with Luma")
    parser.add_argument("--end", help="Optional final image URL")
    args = parser.parse_args()
    if args.end and not args.start:
        parser.error("--end requires --start")
    for url in (args.start, args.end):
        if url is not None:
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username is not None
            ):
                parser.error("Use public HTTPS images without embedded credentials.")
    if not getenv("OPENAI_API_KEY") or not getenv("LUMAAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY and LUMAAI_API_KEY.")

    from agno.tools.lumalab import LumaLabTools

    luma = LumaLabTools()
    # The SDK requires a model, which the toolkit does not yet pass.
    luma.client.generations.create = partial(
        luma.client.generations.create, model="ray-2"
    )

    @tool(stop_after_tool_call=True)
    def make_video(agent: Agent, prompt: str) -> ToolResult:
        """Generate a video with the caller's chosen keyframes, if any."""
        if args.start:
            return luma.image_to_video(agent, prompt, args.start, args.end)
        return luma.generate_video(agent, prompt)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[make_video],
        tool_choice="required",
        tool_call_limit=1,
        send_media_to_model=False,
    )
    response = agent.run("Generate a video of clouds drifting over a mountain lake.")
    response.raise_for_status()
    if not response.videos or not response.videos[0].url:
        raise SystemExit("Luma returned no video URL. Check the job before retrying.")
    print(response.videos[0].url)
