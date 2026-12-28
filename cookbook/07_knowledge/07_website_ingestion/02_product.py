"""Index the product site, staying on its host."""

from knowledge import knowledge

if __name__ == "__main__":
    report = knowledge.ingest(
        url="https://www.agno.com", max_pages=5, on_progress=print
    )
    print(report.selected)
