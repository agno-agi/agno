"""Turn a short news bulletin into a typed summary."""

from agno.agent import Agent
from pydantic import BaseModel, Field


class BreakingNewsSummary(BaseModel):
    topic: str
    summary: str = Field(description="One sentence about the main change")
    key_updates: list[str] = Field(description="Facts reported in the bulletin")
    overall_sentiment: str = Field(description="The tone of the coverage")


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=BreakingNewsSummary,
    )
    result = agent.run(
        "Summarize only this sample bulletin. The city library will reopen on Monday. "
        "It now has a reading room and will stay open until 8 pm on Fridays."
    )
    result.raise_for_status()
    if not isinstance(result.content, BreakingNewsSummary):
        raise RuntimeError("Expected a structured news summary.")
    print(result.content.model_dump_json(indent=2))
