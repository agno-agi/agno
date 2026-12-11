"""Suprsonic MCP Agent - Research a Company and Find Verified Work Emails

Connect an Agno agent to Suprsonic's hosted MCP server. Suprsonic serves web
search, scraping, company data, website intelligence, email finding and
verification (and transcription, speech, images and documents) through one API
key. This example keeps six of its tools with `include_tools` and runs an
account research task: from a company's domain to a short brief and a verified
contact.

Setup:
1. Install dependencies: `uv pip install "agno[mcp,openai]"`
2. Create a Suprsonic API key at https://suprsonic.ai/get-api-key
   (a new account gets 25 free credits once its email is confirmed)
3. Set `SUPRSONIC_API_KEY` and `OPENAI_API_KEY` in your environment

Run: `python cookbook/91_tools/mcp/suprsonic.py`

Suprsonic MCP docs: https://suprsonic.ai/mcp
"""

import asyncio
from os import getenv
from textwrap import dedent

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools
from agno.utils.log import log_error

SUPRSONIC_MCP_URL = "https://suprsonic.ai/v1/mcp"

# The server lists 26 tools; the agent only sees the ones this task needs.
RESEARCH_TOOLS = [
    "search",
    "scrape",
    "companies",
    "site-intel",
    "emails",
    "email-verify",
]


async def run_agent(task: str) -> None:
    """Connect to Suprsonic and run one account research task."""
    api_key = getenv("SUPRSONIC_API_KEY")
    if not api_key:
        log_error("SUPRSONIC_API_KEY environment variable not set.")
        return

    async with MCPTools(
        url=SUPRSONIC_MCP_URL,
        transport="streamable-http",
        headers={"Authorization": f"Bearer {api_key}"},
        include_tools=RESEARCH_TOOLS,
    ) as suprsonic_tools:
        agent = Agent(
            name="AccountResearchAgent",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[suprsonic_tools],
            markdown=True,
            instructions=dedent("""\
                You research companies with Suprsonic's tools and write short,
                sourced account briefs.

                - Start with companies for the domain, then scrape the homepage or
                  the page the task names; never describe a company from its name alone
                - Use site-intel for the tech stack and email security, and search for
                  recent news, citing each claim with its URL
                - Find a person's address with emails (first name, last name, domain);
                  never guess or construct an address yourself
                - Run email-verify on every address before you report it, and give its
                  status as returned: valid, invalid, unknown or do_not_mail
                - Every call costs credits, so call each tool once per company and
                  reuse what comes back
            """),
        )
        await agent.aprint_response(input=task, stream=True)


if __name__ == "__main__":
    asyncio.run(
        run_agent(
            "Research agno.com: what the company does, its size and headquarters, "
            "the stack its website runs on, and any news from the last six months."
        )
    )

# More example queries:
"""
- "Compare the tech stacks of linear.app and height.app and say which one runs on Vercel."
- "For each of these domains, give me industry, headcount and headquarters: stripe.com, ramp.com, brex.com"
- "Find and verify the work email of <first name> <last name> at <company domain>."
- "Is jane@example.com a deliverable address? If not, find the right one for Jane Doe at example.com."
- "Read https://www.agno.com/pricing and summarize the plans in a table."
"""
