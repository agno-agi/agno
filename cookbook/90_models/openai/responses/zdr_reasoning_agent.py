"""Continue a reasoning conversation with OpenAI response storage disabled.

Agno keeps the conversation in memory for this process. Setting store=False
does not establish an account's Zero Data Retention eligibility.
"""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id="gpt-5.6-terra", store=False, reasoning_summary="auto"
        ),
        db=InMemoryDb(),
        add_history_to_context=True,
    )

    for question in (
        "We need to seat 38 guests at tables of six. How many tables do we need?",
        "How many seats will be empty?",
        "If five more guests arrive, how many extra tables do we need?",
    ):
        response = agent.run(question)
        response.raise_for_status()
        print(question)
        print(response.content)
