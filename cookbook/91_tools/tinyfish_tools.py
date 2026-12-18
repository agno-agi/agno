"""
TinyFish Tools
=============================

Demonstrates TinyFish web search and page fetching.

Set TINYFISH_API_KEY first. Create a key at https://agent.tinyfish.ai/api-keys.
"""

import asyncio

from agno.agent import Agent
from agno.tools.tinyfish import TinyFishTools

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

# Example 1: default TinyFishTools — web search and page fetching
agent = Agent(tools=[TinyFishTools()])

# Example 2: search only, localized, JSON output and more results
search_agent = Agent(
    tools=[
        TinyFishTools(
            enable_fetch=False,
            location="US",
            language="en",
            format="json",
            max_results=10,
        )
    ]
)

# Example 3: search limited to specific domains
docs_agent = Agent(tools=[TinyFishTools(include_domains=["docs.python.org", "peps.python.org"])])

# Example 4: fetch only — read known URLs as clean markdown
fetch_agent = Agent(tools=[TinyFishTools(enable_search=False)])

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response(
        "Search for recent developments in small language models, then read the "
        "two most relevant pages and summarize them",
        markdown=True,
    )

    search_agent.print_response(
        "Find primary sources on the state of open-weight model licensing",
        markdown=True,
    )

    docs_agent.print_response("What changed in the latest Python release?", markdown=True)

    fetch_agent.print_response(
        "Read https://docs.agno.com/introduction and summarize what Agno is",
        markdown=True,
    )

    # agent.aprint_response() runs the toolkit's async variants
    asyncio.run(
        agent.aprint_response(
            "Search for what is new in Python 3.13 and read the official release notes",
            markdown=True,
        )
    )
