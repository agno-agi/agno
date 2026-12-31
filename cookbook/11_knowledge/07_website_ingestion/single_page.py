"""Fetch one published Markdown page without crawling the site."""

from knowledge import build_knowledge

if __name__ == "__main__":
    knowledge = build_knowledge()
    report = knowledge.ingest(
        url="https://docs.agno.com/tools/tool-call-limit.md",
        max_pages=1,
        on_progress=print,
    )
    print(report.selected)
