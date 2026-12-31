"""List the formats available to Docling and check audio dependencies."""

from agno.knowledge.document import Document


def preview(label: str, documents: list[Document]) -> None:
    """Show the first chunk and surface failed conversions."""
    if not documents or not documents[0].content.strip():
        raise SystemExit(f"Docling returned no content for {label}.")
    print(f"\n{label} — {len(documents)} chunks")
    print(documents[0].content[:400])


if __name__ == "__main__":
    from agno.knowledge.reader.docling_reader import DoclingReader

    formats = DoclingReader.get_supported_content_types()
    print("Supported types", ", ".join(item.value for item in formats))
    missing = DoclingReader.get_missing_read_time_packages()
    if missing:
        print("Missing audio dependencies", ", ".join(missing))
    else:
        print("Audio dependencies detected.")
