"""Use a separate reasoning model to check a tricky counting question."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=OpenAIResponses(id="gpt-5.6-sol", reasoning_effort="high"),
    )
    reply = agent.run(
        "A farmer has 17 sheep. All but nine leave the pen. "
        "How many remain inside? Explain the phrase that determines the answer."
    )
    reply.raise_for_status()
    print(reply.content)
