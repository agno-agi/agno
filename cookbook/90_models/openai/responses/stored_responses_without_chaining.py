"""Store responses at OpenAI while Agno supplies the history for each request."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id="gpt-6.1-terra",
            store=True,
            use_previous_response_id=False,
        ),
        db=InMemoryDb(),
        session_id="project",
        add_history_to_context=True,
        num_history_runs=2,
        instructions="Answer briefly using the conversation history when relevant.",
    )

    agent.print_response(
        "My project is called Cedar. Remember its name for this conversation."
    )
    agent.print_response("What is my project called?", stream=True)
