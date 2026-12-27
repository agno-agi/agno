"""Have a style advisor plan a transformation and a second agent apply it with Fal."""

from os import environ

from agno.agent import Agent
from agno.team import Team

if __name__ == "__main__":
    if not environ.get("FAL_KEY"):
        raise SystemExit("Set FAL_KEY for the Fal client.")

    from agno.tools.fal import FalTools

    advisor = Agent(
        name="Style Advisor",
        model="openai:gpt-6.1-terra",
        role="Suggest a palette and lighting for the requested scene in one sentence.",
    )
    artist = Agent(
        name="Image Transformer",
        model="openai:gpt-6.1-terra",
        role="Use the supplied URL, scene and style advice to call image_to_image once.",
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
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[advisor, artist],
        instructions="""\
Ask the Style Advisor for a palette and lighting first.
Give the original image URL, scene and advice to the Image Transformer.
Return the style advice as the caption.
""",
        tool_call_limit=2,
    )
    source = "https://fal.media/files/koala/Chls9L2ZnvuipUTEwlnJC.png"
    result = team.run(
        f"Restyle {source} as a watercolor of a cat dressed as a wizard in a forest."
    )
    result.raise_for_status()
    if not result.images or not result.images[0].url:
        raise SystemExit(
            "Fal returned no image URL. Check the source URL and your account."
        )
    print(result.content)
    print(result.images[0].url)
