"""Read a PDF from a path, a string and a memory buffer, with an optional URL."""

from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--remote", action="store_true", help="Also fetch a recipe PDF")
    args = parser.parse_args()

    from agno.knowledge.reader.docling_reader import DoclingReader
    from check_formats import preview

    pdf = Path(__file__).resolve().parents[3] / "testing_resources/cv_1.pdf"
    reader = DoclingReader(allowed_hosts=["agno-public.s3.amazonaws.com"])

    preview("Path", reader.read(pdf))
    preview("String", reader.read(str(pdf)))
    preview("BytesIO", reader.read(BytesIO(pdf.read_bytes()), name=pdf.name))
    if args.remote:
        url = "https://agno-public.s3.amazonaws.com/recipes/thai_recipes_short.pdf"
        preview("URL", reader.read(url))
