"""Preview a title slide before creating a new Google presentation."""

import json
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

    args = parser.parse_args()
    title = "Business Review"
    print("New presentation:", title, "Prepared by the strategy team")

    if not args.create:
        print("Preview only. Pass --create to continue.")
        raise SystemExit(0)
    if input("Type CREATE to create this presentation: ") != "CREATE":
        print("Cancelled.")
        raise SystemExit(0)
    with TemporaryDirectory() as folder:
        slides = GoogleSlidesTools(
            include_tools=["create_presentation", "add_slide"],
            scopes=["https://www.googleapis.com/auth/presentations"],
            token_path=f"{folder}/slides.json",
        )
        deck = checked(slides.create_presentation(title))
        print("Created:", deck["url"])
        deck_id = deck["presentation_id"]
        cover = checked(
            slides.add_slide(
                deck_id,
                layout="TITLE",
                title=title,
                subtitle="Prepared by the strategy team",
            )
        )
        print("Cover:", cover["slide_id"])
