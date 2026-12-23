"""Discover documentation pages without a selection model."""

from knowledge import knowledge

if __name__ == "__main__":
    report = knowledge.ingest(url="https://docs.agno.com", on_progress=print)
    print(report.sources)
