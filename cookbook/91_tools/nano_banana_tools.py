"""
Example showing how to use the NanoBananaTools toolkit with your Agno Agent.

Usage:
- Set your Google API key as environment variable: `export GOOGLE_API_KEY="your_api_key"`
- Run `uv pip install agno google-genai Pillow` to install dependencies
"""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.tools.nano_banana import NanoBananaTools

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


# Example 1: Basic NanoBanana agent with default settings
agent = Agent(tools=[NanoBananaTools()], name="NanoBanana Image Generator")

# Example 2: Custom aspect ratio generator
portrait_agent = Agent(
    tools=[
        NanoBananaTools(
            aspect_ratio="2:3",  # Portrait orientation
        )
    ],
    name="Portrait NanoBanana Generator",
)

# Example 3: Widescreen generator for panoramic images
widescreen_agent = Agent(
    tools=[
        NanoBananaTools(
            aspect_ratio="16:9"  # Widescreen format
        )
    ],
    name="Widescreen NanoBanana Generator",
)

# Example 4: Reference images attached to the run are passed to the tool automatically
editor_agent = Agent(
    tools=[NanoBananaTools()],
    instructions="When the user attaches an image, use it as the reference for the generated image.",
    name="NanoBanana Image Editor",
)

# Test basic generation

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response(
        "Generate an image of a futuristic city with flying cars",
        markdown=True,
    )

    # Generate and save an image
    response = widescreen_agent.run(
        "Create a panoramic nature scene with mountains and a lake at sunset",
        markdown=True,
    )

    # Save the generated image if available
    if response.images and response.images[0].content:
        output_path = Path("generated_image.png")
        with open(output_path, "wb") as f:
            f.write(response.images[0].content)

        print(f"Image was succesfully generated and saved to: {output_path}")

    # Recreate a reference image in a new style
    edit_response = editor_agent.run(
        "Recreate this scene entirely out of bananas, keeping the same composition.",
        images=[
            Image(url="https://agno-public.s3.amazonaws.com/images/krakow_mariacki.jpg")
        ],
    )

    if edit_response.images and edit_response.images[0].content:
        edit_path = Path("banana_scene.png")
        with open(edit_path, "wb") as f:
            f.write(edit_response.images[0].content)

        print(f"Edited image saved to: {edit_path}")
