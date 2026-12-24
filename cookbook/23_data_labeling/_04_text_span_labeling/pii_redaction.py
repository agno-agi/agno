"""Replace detected details in a fictional customer message."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class PIIItem(BaseModel):
    text: str = Field(
        ..., min_length=1, description="Exact substring containing the PII"
    )
    type: Literal["email", "phone", "ssn", "credit_card", "person_name"]


class PIIDetection(BaseModel):
    items: list[PIIItem]


instructions = """\
Identify names, email addresses, phone numbers, Social Security numbers and card numbers.
Copy the exact text of each match. Python will replace the values later.
"""


def redact(text: str, items: list[PIIItem]) -> str:
    """Replace each detected span with a token of the form [TYPE]."""
    out = text
    for item in sorted(items, key=lambda item: len(item.text), reverse=True):
        out = out.replace(item.text, f"[{item.type.upper()}]")
    return out


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=PIIDetection,
    )
    text = (
        "Customer Jane Doe called from 415-555-0199 about her order. "
        "She asked us to email jane.doe@example.com with the receipt. "
        "Card on file ends 4242 4242 4242 4242."
    )
    run = agent.run(text)
    run.raise_for_status()
    if not isinstance(run.content, PIIDetection):
        raise RuntimeError("Expected PIIDetection output.")
    detection = run.content
    print("Detected labels:", [item.type for item in detection.items])
    print("Draft:", redact(text, detection.items))
