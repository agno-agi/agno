"""Use a completed response as the subject line of a draft email."""

from agno.agent import Agent, RunOutput

agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write a subject line of at most eight words.
Return just the subject line without a prefix or quotes.
""",
)

if __name__ == "__main__":
    body = "Friday's workshop has moved to the library. We still start at 10 am."
    response: RunOutput = agent.run(body)
    response.raise_for_status()
    print("Subject:", response.content)
    print(body)
