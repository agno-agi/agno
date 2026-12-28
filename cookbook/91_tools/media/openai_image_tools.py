"""Save a café scene, a panorama or two icons from a single GPT Image request."""

from argparse import ArgumentParser
from os import getenv
from tempfile import NamedTemporaryFile

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "scene", nargs="?", choices=["cafe", "panorama", "icons"], default="cafe"
    )
    scene = parser.parse_args().scene
    if not getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY.")

    from agno.tools.openai import OpenAITools

    prompts = {
        "cafe": "Generate an image of a cozy coffee shop interior.",
        "panorama": "Generate a panoramic view of a lake at sunset.",
        "icons": "Generate two simple red apple icons with different silhouettes.",
    }
    quality = {"cafe": "auto", "panorama": "high", "icons": "low"}
    count = 2 if scene == "icons" else 1
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            OpenAITools(
                enable_transcription=False,
                enable_speech_generation=False,
                image_model="gpt-image-2.6-flare",
                image_size="1536x1024" if scene == "panorama" else "auto",
                image_quality=quality[scene],
                image_n=count,
                stop_after_tool_call_tools=["generate_image"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
        send_media_to_model=False,
    )
    response = agent.run(prompts[scene])
    response.raise_for_status()
    if not response.images or len(response.images) != count:
        raise SystemExit("OpenAI did not return the requested number of images.")
    for image in response.images:
        if not image.content:
            raise SystemExit("Expected image bytes from GPT Image.")
        suffix = {"image/jpeg": ".jpg", "image/webp": ".webp"}.get(
            image.mime_type or "", ".png"
        )
        with NamedTemporaryFile(
            prefix=f"{scene}-", suffix=suffix, delete=False
        ) as output:
            output.write(image.content)
        print("Saved", output.name)
