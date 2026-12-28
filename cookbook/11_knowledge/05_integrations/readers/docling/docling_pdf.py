"""Compare Docling exports of one PDF and optionally convert two public PDFs."""

from argparse import ArgumentParser
from pathlib import Path

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--remote", action="store_true", help="Include recipes and the Docling paper"
    )
    args = parser.parse_args()

    from agno.knowledge.reader.docling_reader import DoclingReader
    from check_formats import preview

    pdf = Path(__file__).resolve().parents[3] / "testing_resources/cv_1.pdf"
    for output in ("markdown", "json", "html", "doctags"):
        reader = DoclingReader(output_format=output)
        preview(output, reader.read(pdf))

    if args.remote:
        recipes = "https://agno-public.s3.amazonaws.com/recipes/thai_recipes_short.pdf"
        paper = "https://arxiv.org/pdf/2408.09869"
        preview("Recipes", DoclingReader(output_format="text").read(recipes))
        preview("Docling paper", DoclingReader().read(paper))
