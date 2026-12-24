"""Compare synchronous and asynchronous streaming from Antigravity."""

import asyncio

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(
            agent="antigravity-preview-09-2026",
            environment="remote",
        )
    )
    agent.print_response(
        "Read Hacker News and summarize three current headlines with links.",
        stream=True,
    )
    asyncio.run(
        agent.aprint_response(
            "Find three new Python projects on GitHub. Include a link and "
            "a sentence about each project.",
            stream=True,
        )
    )
