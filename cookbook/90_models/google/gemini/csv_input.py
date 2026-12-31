"""Calculate a travel expense total from an attached CSV."""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    csv_path = cookbook / "99_docs/sdk/setup/data/receipts.csv"

    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    agent.print_response(
        "Sum the amount_gbp column and identify the largest expense.",
        files=[File(filepath=csv_path, mime_type="text/csv")],
    )
