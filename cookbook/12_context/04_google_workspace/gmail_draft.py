"""Summarize unread email or save a reply as a draft for review."""

import argparse
import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--draft", action="store_true", help="Save a real draft in Gmail."
    )
    args = parser.parse_args()

    from agno.context.gmail import GmailContextProvider
    from agno.tools.google.gmail import GmailTools

    write_tools = None
    if args.draft:
        write_tools = [
            GmailTools(
                token_path="gmail_token.json",
                scopes=["https://www.googleapis.com/auth/gmail.compose"],
                include_tools=["create_draft_email"],
            )
        ]
    gmail = GmailContextProvider(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        write=args.draft,
        write_tools=write_tools,
        write_instructions="""\
Use create_draft_email to save one draft for review.
Report the draft ID so the user can find it in Gmail.
""",
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=gmail.get_tools(),
        instructions=gmail.instructions(),
        add_datetime_to_context=True,
    )
    prompt = (
        "Find the latest unanswered email. Draft a brief reply and save it in Gmail."
        if args.draft
        else "Summarize the last three days of unread email by sender and request."
    )
    await agent.aprint_response(prompt, stream=True)


if __name__ == "__main__":
    asyncio.run(main())
