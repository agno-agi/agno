"""Calculate a travel expense total from an attached CSV."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.media import File
    from agno.models.anthropic import Claude

    cookbook = Path(__file__).resolve().parents[2]
    csv_path = cookbook / "99_docs/sdk/setup/data/receipts.csv"

    agent = Agent(model=Claude(id="claude-sonnet-4-6"))

    agent.print_response(
        "Sum the amount_gbp column and identify the largest expense.",
        files=[File(filepath=csv_path, mime_type="text/csv")],
        stream=True,
    )
