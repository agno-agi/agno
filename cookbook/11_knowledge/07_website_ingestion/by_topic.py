"""Add a new topic without removing earlier pages."""

from knowledge import build_knowledge

if __name__ == "__main__":
    knowledge = build_knowledge()
    report = knowledge.ingest(
        url="https://docs.agno.com",
        max_pages=5,
        instructions="""\
        Focus on building multi-agent teams and workflows.
        Include an example of each.
        """,
        model="openai:gpt-6.1-terra",
        on_progress=print,
    )
    print(report.selected)
