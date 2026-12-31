"""Check the week for conflicts or schedule a planning session."""

import argparse
import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="Create a real event on your primary calendar.",
    )
    args = parser.parse_args()

    from agno.context.calendar import GoogleCalendarContextProvider
    from agno.tools.google.calendar import GoogleCalendarTools

    write_tools = None
    if args.schedule:
        write_tools = [
            GoogleCalendarTools(
                token_path="calendar_token.json",
                include_tools=["create_event"],
            )
        ]
    calendar = GoogleCalendarContextProvider(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        write=args.schedule,
        write_tools=write_tools,
        write_instructions="""\
Use create_event to schedule one planning session without attendees.
Report the confirmed time and the event link.
""",
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=calendar.get_tools(),
        instructions=calendar.instructions(),
        add_datetime_to_context=True,
    )
    prompt = (
        "Find a free 30-minute slot tomorrow afternoon and create a Weekly Planning "
        "event for me alone if a slot is available."
        if args.schedule
        else "List this week's meetings by day and time. Flag scheduling conflicts."
    )
    await agent.aprint_response(prompt, stream=True)


if __name__ == "__main__":
    asyncio.run(main())
