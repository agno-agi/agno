"""Prepare a read-only briefing from Google Calendar, Gmail and Drive."""

import argparse
import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

PROMPTS = {
    "meeting": (
        "Prepare me for my next meeting. Find it on my calendar, look up recent "
        "emails from the attendees and find relevant documents in Google Drive."
    ),
    "follow-up": (
        "Check today's meetings and unread emails. If a recent meeting has action "
        "items in an email thread, suggest a follow-up reply here for review."
    ),
    "morning": (
        "What meetings do I have today? Flag urgent unread emails and recently "
        "shared documents I should review."
    ),
}


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=PROMPTS, default="meeting")
    args = parser.parse_args()

    from agno.context.calendar import GoogleCalendarContextProvider
    from agno.context.gdrive import GoogleDriveContextProvider
    from agno.context.gmail import GmailContextProvider

    model = OpenAIResponses(id="gpt-6.1-terra")
    drive = GoogleDriveContextProvider(model=model)
    gmail = GmailContextProvider(model=model, write=False)
    calendar = GoogleCalendarContextProvider(model=model, write=False)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[*calendar.get_tools(), *gmail.get_tools(), *drive.get_tools()],
        instructions="""\
Use query_calendar for meeting times and attendees.
Use query_gmail for email threads and query_gdrive for supporting documents.
Link to the original messages and files when possible.
""",
        add_datetime_to_context=True,
    )
    await agent.aprint_response(PROMPTS[args.task], stream=True)


if __name__ == "__main__":
    asyncio.run(main())
