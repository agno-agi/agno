"""Read the assistant's opening greeting back from a new conversation."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        introduction="Hello! I'm your Python tutor. What would you like to build?",
        add_history_to_context=True,
    )
    response = agent.run(
        "Help me check whether a word is a palindrome.", session_id="lesson"
    )
    response.raise_for_status()

    for message in agent.get_chat_history(session_id="lesson"):
        print(message.role, message.content)
