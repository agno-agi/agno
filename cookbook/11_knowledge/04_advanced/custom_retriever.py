"""Search a small staff handbook with a custom retriever and no vector database."""

import re
from typing import Optional

from agno.agent import Agent

HANDBOOK = [
    {"name": "Engineering", "content": "Engineering uses Python and TypeScript."},
    {"name": "Sales", "content": "Q4 sales revenue was $2.3M across 145 deals."},
    {"name": "HR", "content": "Our PTO policy allows 25 days of leave per year."},
]


def company_retriever(
    query: str, num_documents: Optional[int] = None, **kwargs
) -> list[dict]:
    """Return entries sharing a keyword with the query."""
    words = set(re.findall(r"\w+", query.lower())) - {
        "what",
        "is",
        "the",
        "our",
        "how",
        "did",
        "in",
        "and",
    }
    matches = [
        entry
        for entry in HANDBOOK
        if words.intersection(re.findall(r"\w+", entry["content"].lower()))
    ]
    return matches[:num_documents]


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge_retriever=company_retriever,
        instructions="""\
Search the staff handbook for the requested policy or figure.
Name the department that provided it.
""",
    )
    agent.print_response("What is our PTO policy?", stream=True)
    agent.print_response("How did sales do in Q4?", stream=True)
