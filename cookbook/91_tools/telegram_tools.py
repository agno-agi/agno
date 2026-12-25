"""Check which Telegram chat your bot is configured to use."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.telegram import TelegramTools

    telegram = TelegramTools(
        chat_id=environ["TELEGRAM_CHAT_ID"],
        enable_send_message=False,
        enable_get_chat=True,
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[telegram],
        instructions="""\
Look up the configured chat. Report its type and title if present.
Omit personal names, usernames and numeric IDs. Report any lookup failure.
""",
    )
    agent.print_response(
        "Is this bot connected to a group chat or a private chat?", stream=True
    )
