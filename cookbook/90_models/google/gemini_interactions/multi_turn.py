"""Let Gemini remember a hiking preference across three turns."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    # Agno keeps the interaction IDs in memory. Google stores the conversation.
    agent = Agent(
        model=GeminiInteractions(id="gemini-3.7-flash"),
        db=InMemoryDb(),
        add_history_to_context=True,
    )
    agent.print_response("My name is Alice and I love hiking in the mountains.")
    agent.print_response("What did I just tell you about myself?")
    agent.print_response("Suggest a destination for my next trip based on my hobby.")
