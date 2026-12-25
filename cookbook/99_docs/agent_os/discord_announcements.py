"""Draft short announcements in a dedicated Discord test channel."""

from typing import TYPE_CHECKING

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if TYPE_CHECKING:
    from agno.integrations.discord import DiscordClient


def build_client() -> "DiscordClient":
    import discord
    from agno.integrations.discord import DiscordClient

    agent = Agent(
        id="announcements",
        model="openai:gpt-6.1-terra",
        instructions="""\
Draft a short community announcement from the details in this thread.
Keep dates and times exactly as supplied. Ask for any missing details.
""",
        db=SqliteDb(db_file="tmp/discord_announcements.db"),
        add_history_to_context=True,
    )
    intents = discord.Intents.default()
    intents.message_content = True
    return DiscordClient(agent=agent, client=discord.Client(intents=intents))


if __name__ == "__main__":
    build_client().serve()
