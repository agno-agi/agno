"""Limit the delegation calls replayed from earlier team requests."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.team import Team

writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Explain the requested term in one sentence.",
)

team = Team(
    # Replay the filtered history explicitly on each request.
    model=OpenAIResponses(id="gpt-6.1-terra", store=False),
    db=InMemoryDb(),
    members=[writer],
    instructions="Delegate each definition to Writer. Return the sentence.",
    add_history_to_context=True,
    num_history_runs=3,
    max_tool_calls_from_history=1,
)

if __name__ == "__main__":
    for term in ("variable", "function", "loop"):
        response = team.run(f"Define a {term}.", session_id="glossary")
        response.raise_for_status()
        history = sum(
            len(message.tool_calls or [])
            for message in response.messages or []
            if message.from_history
        )
        stored = team.get_session_messages(session_id="glossary")
        total = sum(len(message.tool_calls or []) for message in stored or [])
        print(term, response.content)
        print(f"Past calls in context {history}, stored calls {total}")
