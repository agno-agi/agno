"""Transform an existing image with the Fal image-to-image tool."""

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
                enable_generate_media=False,
                enable_image_to_image=True,
                stop_after_tool_call_tools=["image_to_image"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
    )
    source = "https://fal.media/files/koala/Chls9L2ZnvuipUTEwlnJC.png"
    result = agent.run(
        f"Restyle {source} as a watercolor of a cat dressed as a wizard in a forest."
    )
    result.raise_for_status()
    if not result.images or not result.images[0].url:
        raise SystemExit(
            "Fal returned no image URL. Check the source URL and your account."
        )
    print(result.images[0].url)
