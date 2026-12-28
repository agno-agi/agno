"""Show how certain the model is about each contact field."""

from typing import Literal, Optional

from agno.agent import Agent
from pydantic import BaseModel, Field


class ConfidentField(BaseModel):
    value: Optional[str] = None
    confidence: Literal["high", "medium", "low"] = Field(
        ..., description="Confidence in the extracted value"
    )


class Contact(BaseModel):
    name: ConfidentField
    email: ConfidentField
    phone: ConfidentField
    company: ConfidentField
    title: ConfidentField


instructions = """\
Copy each contact detail exactly as written. Use null for missing values.
Rate each field high for an explicit value, medium for a partial one or low for a missing or ambiguous one.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Contact,
    )
    samples = [
        "Sarah Johnson, VP of Marketing at Acme Corp. sarah@example.com / +1-555-0102.",
        "ping @mike on the eng team",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Contact):
            raise ValueError("Expected a Contact result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
