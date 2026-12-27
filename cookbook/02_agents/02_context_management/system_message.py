"""Give the agent a custom system message for a technical explanation."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    system_message="""\
You write for readers who are building their first website.
Give three bullet points. End with a concrete example.
""",
)

if __name__ == "__main__":
    agent.print_response("How do HTTP cookies work?", stream=True)
