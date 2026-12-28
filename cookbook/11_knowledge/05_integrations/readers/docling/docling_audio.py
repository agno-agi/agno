"""Transcribe three audio formats and preview HTML, Markdown and WebVTT."""

from pathlib import Path

if __name__ == "__main__":
    from agno.knowledge.reader.docling_reader import DoclingReader
    from check_formats import preview

    missing = DoclingReader.get_missing_read_time_packages()
    if missing:
        raise SystemExit(f"Install audio dependencies first: {', '.join(missing)}")

    samples = Path(__file__).resolve().parents[3] / "testing_resources"
    for filename, output in [
        ("agno_description.wav", "html"),
        ("agno_description.mp3", "markdown"),
        ("agno_description.mp4", "vtt"),
    ]:
        reader = DoclingReader(output_format=output)
        preview(f"{filename} as {output}", reader.read(samples / filename))
