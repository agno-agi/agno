"""Preview a video reference and caption for a new Google presentation."""

import json
import re
from argparse import ArgumentParser
from tempfile import TemporaryDirectory


def checked(response: str) -> dict:
    result = json.loads(response)
    if result.get("error") or result.get("warnings"):
        raise SystemExit(result.get("error") or result["warnings"])
    if "slide_id" in result and any(
        result.get(key) for key in ("title", "subtitle", "body", "body_2")
    ):
        raise SystemExit("Some text was not placed. Check the slide layout.")
    return result


if __name__ == "__main__":
    from agno.tools.google.slides import GoogleSlidesTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--create", action="store_true", help="Ask before creating a new presentation."
    )
    parser.add_argument(
        "--video-id", help="ID of a YouTube video you own or have permission to use."
    )
    args = parser.parse_args()
    title = "Product Demo"
    print("New presentation:", title)
    if not args.video_id and not args.create:
        print(
            "Preview only. Use --video-id with your own video to place it above the caption."
        )
        raise SystemExit(0)
    if not args.video_id or not re.fullmatch(r"[A-Za-z0-9_-]{11}", args.video_id):
        parser.error("Supply --video-id with an 11-character ID for your own video.")
    print("Video:", args.video_id, "with a walkthrough caption")
    if not args.create:
        print("Preview only. Pass --create to continue.")
        raise SystemExit(0)
    if input("Type CREATE to create this presentation: ") != "CREATE":
        print("Cancelled.")
        raise SystemExit(0)
    with TemporaryDirectory() as folder:
        slides = GoogleSlidesTools(
            include_tools=[
                "create_presentation",
                "add_slide",
                "insert_youtube_video",
                "add_text_box",
            ],
            scopes=["https://www.googleapis.com/auth/presentations"],
            token_path=f"{folder}/slides.json",
        )
        deck = checked(slides.create_presentation(title))
        print("Created:", deck["url"])
        deck_id = deck["presentation_id"]
        cover = checked(slides.add_slide(deck_id, layout="TITLE_ONLY", title=title))
        print("Cover:", cover["slide_id"])
        slide_id = cover["slide_id"]
        checked(
            slides.insert_youtube_video(
                deck_id, slide_id, args.video_id, x=2, y=1.5, width=6, height=3
            )
        )
        checked(
            slides.add_text_box(
                deck_id,
                slide_id,
                "Watch the product walkthrough",
                x=2,
                y=4.6,
                width=6,
                height=0.6,
            )
        )
