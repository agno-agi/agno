"""Extract invoice details from JPEG and PNG images with Docling."""

from pathlib import Path

if __name__ == "__main__":
    from agno.knowledge.reader.docling_reader import DoclingReader
    from check_formats import preview

    samples = Path(__file__).resolve().parents[3] / "testing_resources"
    for filename, output in [
        ("restaurant_invoice.jpeg", "text"),
        ("restaurant_invoice.png", "markdown"),
    ]:
        reader = DoclingReader(output_format=output)
        preview(f"{filename} as {output}", reader.read(samples / filename))
