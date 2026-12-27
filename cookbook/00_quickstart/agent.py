"""Turn a quarterly update into a question for the next earnings call."""

from agno.agent import Agent

agent = Agent(
    name="Research Analyst",
    model="openai:gpt-6.1-terra",
    instructions="""\
Summarize the two changes in one sentence.
Ask one question that would help explain the difference.
""",
)

if __name__ == "__main__":
    agent.print_response(
        "A chipmaker reported a 12% increase in revenue and a 30% increase in inventory."
    )
