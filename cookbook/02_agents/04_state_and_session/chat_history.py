"""Read the user and assistant messages saved after each turn."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        user_id="maya",
        instructions="Give one practical suggestion in a single sentence.",
    )
    for request in (
        "I want to plant mint on a sunny balcony.",
        "How often should I water it?",
    ):
        result = agent.run(request, session_id="maya-garden")
        result.raise_for_status()
        print("Conversation so far")
        for message in agent.get_chat_history(session_id="maya-garden"):
            print(message.role, message.content)
