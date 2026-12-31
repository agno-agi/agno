"""Ask a model to choose a small cross-section of a large site."""

from knowledge import build_knowledge

if __name__ == "__main__":
    knowledge = build_knowledge()
    report = knowledge.ingest(
        url="https://docs.agno.com",
        max_pages=10,
        model="openai:gpt-6.1-terra",
        on_progress=print,
    )
    print(report.model_dump_json(indent=2))
