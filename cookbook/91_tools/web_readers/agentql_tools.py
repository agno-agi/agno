"""Read the visible text on a sample page in Chromium."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.agentql import AgentQLTools

    if not environ.get("AGENTQL_API_KEY"):
        raise SystemExit("Set AGENTQL_API_KEY before running this example.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[AgentQLTools()],
        instructions="""\
Read the page once. Report its heading and explain its purpose in one sentence.
Use only text from the page.
""",
    )
    agent.print_response("What is https://example.com/ for?", stream=True)
