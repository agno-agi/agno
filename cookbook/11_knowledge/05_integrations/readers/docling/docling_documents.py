"""Read slides, a project proposal and a Word template with Docling."""

from pathlib import Path

if __name__ == "__main__":
    from agno.knowledge.reader.docling_reader import DoclingReader
    from check_formats import preview

    samples = Path(__file__).resolve().parents[3] / "testing_resources"
    for filename, output in [
        ("ai_presentation.pptx", "markdown"),
        ("project_proposal.docx", "markdown"),
        ("meeting_notes_template.dotx", "text"),
    ]:
        reader = DoclingReader(output_format=output)
        preview(f"{filename} as {output}", reader.read(samples / filename))
