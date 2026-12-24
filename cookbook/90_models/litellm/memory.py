"""Continue a story with LiteLLM and inspect the messages kept in memory."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    agent = Agent(
        model=LiteLLM(id="openai/gpt-5.6-luna"),
        db=InMemoryDb(),
        add_history_to_context=True,
        num_history_runs=3,
    )
    for prompt in (
        "Start a mystery about a missing train ticket in two sentences.",
        "Add a third sentence that explains where the ticket went.",
    ):
        response = agent.run(prompt)
        response.raise_for_status()
        print("Saved conversation")
        for message in agent.get_session_messages():
            if message.role in {"user", "assistant"}:
                print(message.role, message.content)
