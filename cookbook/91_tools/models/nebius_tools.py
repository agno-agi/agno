"""Inspect the old Nebius image settings without calling the retired service."""

from argparse import ArgumentParser

from agno.tools.models.nebius import NebiusTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        choices=[
            "black-forest-labs/flux-schnell",
            "black-forest-labs/flux-dev",
            "stability-ai/sdxl",
        ],
        default="black-forest-labs/flux-schnell",
    )
    parser.add_argument(
        "--disable", action="store_true", help="Leave the image tool unregistered."
    )
    args = parser.parse_args()

    tools = NebiusTools(
        api_key="offline",
        image_model=args.model,
        image_size="1024x1024",
        enable_generate_image=not args.disable,
    )
    print("Legacy model:", tools.image_model)
    print("Image size:", tools.image_size)
    print("Registered tools:", ", ".join(tools.get_functions()) or "none")
    print("The hosted image service is retired. No request was sent.")
