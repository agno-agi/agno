"""
Desearch Tools
==============

Demonstrates web search, AI search, URL content extraction, and X (Twitter)
search powered by the Desearch API.

Prerequisites:
- Create an account at https://console.desearch.ai/ and generate an API key
- Set the API key environment variable:
    export DESEARCH_API_KEY=<your-api-key>
"""

import asyncio
from os import getenv

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.desearch import DesearchTools

# ---------------------------------------------------------------------------
# Create Tools & Agents
# ---------------------------------------------------------------------------

# Default DesearchTools enables web_search and ai_search (reads DESEARCH_API_KEY from env)
search_agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[DesearchTools(api_key=getenv("DESEARCH_API_KEY"), include_summary=True)],
    markdown=True,
)

# Enable optional extract_url and x_search tools explicitly (or pass all=True)
full_tools = DesearchTools(
    api_key=getenv("DESEARCH_API_KEY"),
    enable_web_search=True,
    enable_ai_search=True,
    enable_extract=True,
    enable_x_search=True,
    include_summary=True,
    max_results=5,
)

full_agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[full_tools],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run Examples
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 80)
    print("DIRECT TOOLKIT CALLS")
    print("=" * 80)

    print("\n--- Web Search ---")
    print(full_tools.web_search("Agno AI agent framework", max_results=3))

    print("\n--- AI Search (with Summary) ---")
    print(
        full_tools.ai_search(
            "Latest developments in open-source AI agents", max_results=3
        )
    )

    print("\n--- URL Extraction ---")
    print(full_tools.extract_url("https://docs.agno.com/introduction"))

    print("\n--- X (Twitter) Search ---")
    print(full_tools.x_search("Agno AI", sort="Latest", max_results=3))

    print("\n" + "=" * 80)
    print("AGENT INTEGRATION (SYNC)")
    print("=" * 80)
    search_agent.print_response(
        "Use AI search to summarize recent developments in multi-agent AI frameworks.",
        markdown=True,
    )

    print("\n" + "=" * 80)
    print("AGENT INTEGRATION (ASYNC)")
    print("=" * 80)
    asyncio.run(
        full_agent.aprint_response(
            "Search X for recent posts about Agno AI and summarize key themes.",
            markdown=True,
        )
    )
