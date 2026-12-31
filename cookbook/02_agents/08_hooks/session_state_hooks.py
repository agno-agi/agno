"""Collect conversation topics in a pre-hook and inspect them after each turn."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.run.agent import RunInput
from pydantic import BaseModel


class ConversationTopics(BaseModel):
    topics: list[str]


analyzer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Extract one or two main topics from the message.
Keep each topic to one or two words.
""",
    output_schema=ConversationTopics,
)


def track_conversation_topics(run_context: RunContext, run_input: RunInput) -> None:
    """Append new topics to this session before the main agent answers."""
    response = analyzer.run(str(run_input.input_content))
    response.raise_for_status()
    if not isinstance(response.content, ConversationTopics):
        raise ValueError("Expected a list of topics.")
    if run_context.session_state is None:
        run_context.session_state = {}
    topics = run_context.session_state.setdefault("topics", [])
    for topic in response.content.topics:
        if topic not in topics:
            topics.append(topic)


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        pre_hooks=[track_conversation_topics],
        db=InMemoryDb(),
        session_id="garden",
    )
    for question in (
        "Which herbs grow well on a sunny windowsill?",
        "How do I make pesto with fresh basil?",
    ):
        answer = agent.run(question)
        answer.raise_for_status()
        print(answer.content)
        print("Topics so far:", agent.get_session_state()["topics"])
