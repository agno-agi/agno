"""Search, fetch and run code in a single Claude conversation."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.anthropic import Claude

if __name__ == "__main__":
    agent = Agent(
        model=Claude(id="claude-sonnet-4-6", betas=["code-execution-2025-08-25"]),
        tools=[
            {"type": "web_search_20250305", "name": "web_search", "max_uses": 3},
            {"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": 3},
            {"type": "code_execution_20250825", "name": "code_execution"},
        ],
        db=InMemoryDb(),
        session_id="python-release",
        add_history_to_context=True,
        num_history_runs=5,
    )
    for prompt in (
        "Find the official Python 3.14 release notes on docs.python.org using web search.",
        "Use web fetch to read that docs.python.org page and summarize the new features.",
        "Use the hosted code execution tool to print the Python version and demonstrate "
        "one of those features if supported. Use only synthetic data.",
    ):
        reply = agent.run(prompt)
        reply.raise_for_status()
        print(reply.content)
