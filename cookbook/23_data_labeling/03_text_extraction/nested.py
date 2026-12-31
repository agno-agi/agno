"""Turn a meeting transcript into assigned action items."""

from typing import Optional

from agno.agent import Agent
from pydantic import BaseModel, Field


class ActionItem(BaseModel):
    owner: str = Field(..., description="Person responsible, as named in the meeting")
    description: str = Field(..., description="What they committed to do")
    due_date: Optional[str] = Field(
        None, description="Due date exactly as stated in the meeting"
    )


class Meeting(BaseModel):
    action_items: list[ActionItem]


instructions = """\
Extract commitments made by a named person. Skip vague group suggestions.
Copy each deadline as stated. Use null if there is no deadline.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Meeting,
    )
    transcript = """\
Mike:  I'll send out the updated roadmap by Friday.
Sarah: Great. And I'll set up the kickoff with the design team next week.
Jess:  We should probably get budget approval at some point.
Mike:  Yeah. Let me draft the budget memo by end of next week so we can
       send it to finance.
"""
    run = agent.run(transcript)
    run.raise_for_status()
    if not isinstance(run.content, Meeting):
        raise ValueError("Expected a Meeting result.")

    print(run.content.model_dump_json(indent=2))
