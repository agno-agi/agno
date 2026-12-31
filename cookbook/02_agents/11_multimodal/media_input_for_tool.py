"""Sum a CSV locally and give the agent only the total."""

import csv
from typing import Optional, Sequence

from agno.agent import Agent
from agno.media import File


def total_sales(files: Optional[Sequence[File]] = None) -> str:
    """Add the dollar amounts in the attached sales CSV."""
    if not files or not files[0].content:
        return "No sales data attached."
    rows = csv.DictReader(files[0].content.decode().splitlines())
    total = sum(int(row["dollars"]) for row in rows)
    return f"Total sales: ${total}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[total_sales],
        send_media_to_model=False,
    )
    sales = File(content=b"customer,dollars\nAda,125\nJo,150\n", mime_type="text/csv")
    agent.print_response(
        "Use total_sales to report total revenue from the attached CSV.",
        files=[sales],
        stream=True,
    )
