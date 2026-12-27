"""Compare the token count for each turn with the total for one session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        add_history_to_context=True,
        instructions="Reply with the name of the capital city.",
    )
    for question in ("What is the capital of France?", "What about Germany?"):
        result = agent.run(question, session_id="capitals")
        result.raise_for_status()
        print(result.content)
        if result.metrics:
            print("Run tokens:", result.metrics.total_tokens)
        session = agent.get_session_metrics(session_id="capitals")
        if session:
            print("Session tokens:", session.total_tokens)
