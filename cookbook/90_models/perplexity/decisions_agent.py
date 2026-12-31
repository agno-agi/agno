"""Route a billing question with a Perplexity agent and a typed ticket."""

from typing import Literal

from agno.agent import Agent
from agno.models.perplexity import PerplexityDecisions
from pydantic import BaseModel, Field


class Ticket(BaseModel):
    """Triage a customer support ticket."""

    area: Literal["billing", "technical", "sales"] = Field(
        description="Which team owns this ticket"
    )
    urgent: bool = Field(
        description="The customer is losing money or has a deadline today"
    )


agent = Agent(model=PerplexityDecisions(), output_schema=Ticket)

if __name__ == "__main__":
    run = agent.run("I was charged twice for my October invoice.")
    run.raise_for_status()
    print(run.content)
    print(run.decisions)
