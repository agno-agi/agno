"""Fetch one published Markdown page without crawling the site."""

from knowledge import knowledge

if __name__ == "__main__":
    report = knowledge.ingest(
        url="https://docs.agno.com/tools/tool-call-limit.md",
        max_pages=1,
        on_progress=print,
    )
    print(report.selected)
