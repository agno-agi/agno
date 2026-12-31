"""Plan a five-slide review with sample metrics and an editable table."""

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
    title = "Engineering Team Q3 Review"
    print("New presentation:", title, "Performance, goals and roadmap")
    plan = [
        {
            "layout": "TITLE_AND_BODY",
            "title": "Agenda",
            "body": "Revenue\nKey metrics\nProduct updates\nQ4 goals",
        },
        {
            "layout": "TITLE_AND_TWO_COLUMNS",
            "title": "Revenue comparison",
            "body": "Q2: $90k MRR",
            "body_2": "Q3: $105k MRR",
        },
        {"layout": "BLANK"},
        {"layout": "SECTION_HEADER", "title": "Q4 goals"},
    ]
    metrics = [
        ["Metric", "Q2", "Q3"],
        ["MRR", "$90k", "$105k"],
        ["Churn", "3%", "2%"],
        ["NPS", "51", "57"],
        ["DAU", "420", "490"],
    ]
    print(json.dumps([plan, metrics], indent=2))
    if not args.create:
        print("Preview only. Pass --create to continue.")
        raise SystemExit(0)
    if input("Type CREATE to create this presentation: ") != "CREATE":
        print("Cancelled.")
        raise SystemExit(0)
    with TemporaryDirectory() as folder:
        slides = GoogleSlidesTools(
            include_tools=["create_presentation", "add_slide", "add_table"],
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
                subtitle="Performance, goals and roadmap",
            )
        )
        print("Cover:", cover["slide_id"])
        for spec in plan:
            slide = checked(slides.add_slide(deck_id, **spec))
            if spec["layout"] == "BLANK":
                checked(
                    slides.add_table(
                        deck_id,
                        slide["slide_id"],
                        rows=len(metrics),
                        columns=3,
                        content=metrics,
                    )
                )
