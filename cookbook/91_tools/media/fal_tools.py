"""Generate a video from one prompt and print the URL returned by Fal."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    if not environ.get("FAL_KEY"):
        raise SystemExit("Set FAL_KEY for the Fal client.")

    from agno.tools.fal import FalTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            FalTools(
                api_key=environ["FAL_KEY"],
                model="fal-ai/hunyuan-video",
                stop_after_tool_call_tools=["generate_media"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
    )
    result = agent.run("Generate a video of a red balloon drifting over the ocean.")
    result.raise_for_status()
    if not result.videos or not result.videos[0].url:
        raise SystemExit("Fal returned no video URL. Check the model and your account.")
    print(result.videos[0].url)
