"""Discover documentation pages without a selection model."""

from knowledge import build_knowledge

if __name__ == "__main__":
    knowledge = build_knowledge()
    report = knowledge.ingest(url="https://docs.agno.com", on_progress=print)
    print(report.sources)
