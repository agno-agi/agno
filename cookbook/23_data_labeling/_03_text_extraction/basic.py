"""Extract a contact from a signature and leave missing fields blank."""

from typing import Optional

from agno.agent import Agent
from pydantic import BaseModel, Field


class Contact(BaseModel):
    name: Optional[str] = Field(None, description="Full name as written")
    email: Optional[str] = Field(None, description="Email address")
    phone: Optional[str] = Field(None, description="Phone number, raw format")
    company: Optional[str] = Field(None, description="Company or organization")
    title: Optional[str] = Field(None, description="Job title")


instructions = """\
Copy each contact detail exactly as written.
Use null for any missing field.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Contact,
    )
    samples = [
        "Hi - Sarah Johnson, VP of Marketing at Acme Corp. "
        "sarah@example.com / +1-555-0102.",
        "regards, Mike (engineering@example.org)",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Contact):
            raise ValueError("Expected a Contact result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
