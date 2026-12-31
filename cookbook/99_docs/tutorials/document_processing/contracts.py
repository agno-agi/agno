"""Route quoted agreement clauses and compare them with a sample template."""

from collections import Counter
from pathlib import Path
from typing import Literal

from agno.agent import Agent
from agno.media import File
from pydantic import BaseModel, PositiveInt
from pypdf import PdfReader

Category = Literal["payment", "termination", "confidentiality", "other"]


class Clause(BaseModel):
    category: Category
    text: str
    page: PositiveInt


class Agreement(BaseModel):
    customer: str | None
    vendor: str | None
    effective_date: str | None
    clauses: list[Clause]


def extract(agent: Agent, filename: str) -> Agreement:
    source = Path(__file__).with_name("samples") / filename
    result = agent.run("Extract the agreement.", files=[File(filepath=source)])
    result.raise_for_status()
    agreement = result.content
    if not isinstance(agreement, Agreement) or not agreement.clauses:
        raise ValueError("Expected an agreement with clauses.")
    pages = PdfReader(source).pages
    for clause in agreement.clauses:
        if (
            not clause.text.strip()
            or clause.page > len(pages)
            or clause.text.strip()
            not in pages[clause.page - 1].extract_text().splitlines()
        ):
            raise ValueError(f"Check the source for the {clause.category} clause.")
    return agreement


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=Agreement,
        instructions="""\
Extract the parties and date. Use null for missing values.
Quote each obligation or termination sentence exactly, including punctuation.
Use one clause per line and number pages starting at 1.
Classify invoicing and payment terms as payment. Ignore the footer.
""",
    )
    template = extract(agent, "template.pdf")
    incoming = extract(agent, "agreement.pdf")
    print(incoming.customer, incoming.vendor, incoming.effective_date)
    for clause in incoming.clauses:
        queue = "Finance" if clause.category == "payment" else "Legal"
        print(queue, "page", clause.page, clause.text)

    # Count repeated clauses so a second sentence in one category is preserved.
    before = Counter((c.category, c.text) for c in template.clauses)
    after = Counter((c.category, c.text) for c in incoming.clauses)
    for category, text in (before - after).elements():
        print("Removed:", category, text)
    for category, text in (after - before).elements():
        print("Added:", category, text)
