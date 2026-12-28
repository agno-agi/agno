"""Convert a patent, a research paper and a company web page with Docling."""

from pathlib import Path

if __name__ == "__main__":
    from agno.knowledge.reader.docling_reader import DoclingReader
    from check_formats import preview

    samples = Path(__file__).resolve().parents[3] / "testing_resources"
    for filename, output in [
        ("patent_sample.xml", "markdown"),
        ("research_paper.tex", "text"),
        ("company_info.html", "json"),
    ]:
        reader = DoclingReader(output_format=output)
        preview(f"{filename} as {output}", reader.read(samples / filename))
