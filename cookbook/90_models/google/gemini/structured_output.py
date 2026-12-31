"""Validate a Gemini event plan with nested contact details."""

from argparse import ArgumentParser
from datetime import date, time, timedelta
from sys import stderr
from typing import Literal, Optional, Union

from agno.agent import Agent
from agno.models.google import Gemini
from agno.run.agent import RunCompletedEvent, RunErrorEvent, RunStartedEvent
from pydantic import BaseModel, Field


class ContactInfo(BaseModel):
    contact_name: str
    contact_method: Literal["email", "phone", "teams", "slack"]
    contact_details: str


class EventSchema(BaseModel):
    event_id: str
    event_name: str
    event_date: date
    start_time: time
    duration: timedelta = Field(description="ISO 8601 duration, for example PT2H30M.")
    status: Literal["planning", "confirmed", "in_progress", "completed", "cancelled"]
    attendee_count: int = Field(ge=1, le=10000)
    budget_range: Union[float, Literal["TBD"]] = Field(
        description="Budget in USD or TBD."
    )
    optional_notes: Optional[str] = None
    contact_info: ContactInfo


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream",
        action="store_true",
        help="Show run progress and read the plan from the completion event.",
    )
    args = parser.parse_args()

    agent = Agent(
        model=Gemini(id="gemini-2.5-pro"),
        output_schema=EventSchema,
        instructions="""\
Use a fictional organizer and an email address at example.com.
Include the local start time and leave the budget as TBD.
""",
    )
    prompt = "Plan a product launch for 150 people in New York next month."
    if args.stream:
        plan = None
        for event in agent.run(prompt, stream=True, stream_events=True):
            if isinstance(event, RunStartedEvent):
                print("Planning the launch...", file=stderr)
            if isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content)
            if isinstance(event, RunCompletedEvent):
                plan = event.content
    else:
        result = agent.run(prompt)
        result.raise_for_status()
        plan = result.content

    if not isinstance(plan, EventSchema):
        raise ValueError("Expected an event plan matching EventSchema.")
    print(plan.model_dump_json(indent=2))
