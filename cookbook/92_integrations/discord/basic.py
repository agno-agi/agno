"""Answer workshop questions in a private test server and remember each thread."""

if __name__ == "__main__":
    import discord
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.integrations.discord import DiscordClient
    from agno.models.openai import OpenAIResponses

    assistant = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        num_history_runs=3,
        instructions="""\
Help the user plan a workshop.
Ask a short follow-up if the schedule is unclear.
""",
    )
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(
        intents=intents, allowed_mentions=discord.AllowedMentions.none()
    )
    DiscordClient(agent=assistant, client=client).serve()
