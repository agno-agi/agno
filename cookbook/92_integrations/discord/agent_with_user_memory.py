"""Remember a fictional reading preference across threads in a private test server."""

if __name__ == "__main__":
    import discord
    from agno.agent import Agent
    from agno.db.in_memory import InMemoryDb
    from agno.integrations.discord import DiscordClient
    from agno.memory import MemoryManager

    db = InMemoryDb()
    assistant = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        memory_manager=MemoryManager(db=db, model="openai:gpt-6.1-terra"),
        enable_agentic_memory=True,
        instructions="""\
Recommend books based on the reader's interests.
Use your memory tool when the reader asks to save a reading preference.
""",
    )
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(
        intents=intents, allowed_mentions=discord.AllowedMentions.none()
    )
    DiscordClient(agent=assistant, client=client).serve()
