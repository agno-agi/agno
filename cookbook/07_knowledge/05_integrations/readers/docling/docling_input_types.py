"""Read the same PDF from a path, a string and a memory buffer, then try a URL."""

from io import BytesIO
from pathlib import Path

if __name__ == "__main__":
    from agno.knowledge.reader.docling_reader import DoclingReader
    from utils import preview

    pdf = Path(__file__).resolve().parents[3] / "testing_resources/cv_1.pdf"
    reader = DoclingReader(allowed_hosts=["agno-public.s3.amazonaws.com"])

    preview("Path", reader.read(pdf))
    preview("String", reader.read(str(pdf)))
    preview("BytesIO", reader.read(BytesIO(pdf.read_bytes()), name=pdf.name))
    url = "https://agno-public.s3.amazonaws.com/recipes/thai_recipes_short.pdf"
    preview("URL", reader.read(url))
