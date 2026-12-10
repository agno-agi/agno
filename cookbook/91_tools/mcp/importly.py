"""Importly MCP Agent - Turn Any Video or Audio Link into Files, Transcripts and Metadata

Connect an Agno agent to Importly's hosted MCP server. Importly turns a link from
YouTube, TikTok, X, podcasts and 1000+ other sites into a downloadable file, a
timestamped transcript, or full metadata, through one API. It runs from servers and
agent sandboxes that normally get blocked, so the agent doesn't maintain any of that
itself.

Setup:
1. Install dependencies: `uv pip install "agno[mcp,openai]"`
2. Create an Importly API key in the dashboard at https://www.importly.io
   (a new account gets $3 of free credit, no card)
3. Set `IMPORTLY_API_KEY` and `OPENAI_API_KEY` in your environment

Run: `python cookbook/91_tools/mcp/importly.py`

Importly MCP docs: https://www.importly.io/docs/integrations/mcp
"""

import asyncio
from os import getenv
from textwrap import dedent

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools
from agno.utils.log import log_error

IMPORTLY_MCP_URL = "https://mcp.importly.io/mcp"


async def run_agent(task: str) -> None:
    """Connect to Importly and run one media task."""
    api_key = getenv("IMPORTLY_API_KEY")
    if not api_key:
        log_error("IMPORTLY_API_KEY environment variable not set.")
        return

    async with MCPTools(
        url=IMPORTLY_MCP_URL,
        transport="streamable-http",
        headers={"Authorization": f"Bearer {api_key}"},
    ) as importly_tools:
        agent = Agent(
            name="MediaAgent",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[importly_tools],
            markdown=True,
            instructions=dedent("""\
                You turn video and audio links into files, transcripts and metadata
                with Importly's tools.

                - Call get_metadata first to see the duration, download options and
                  whether the link is a single item or a collection; don't guess from
                  the URL
                - For a playlist, channel, profile or podcast feed, use
                  list_collection_items to page through it, then act on each item
                - Jobs are async: a submit tool returns a jobId, so poll the matching
                  check tool until the job is done before reporting a result
                - transcribe_media returns timestamped segments; quote with the time,
                  and say so when a video has no captions
                - Each job costs credit, so run a link once and reuse what comes back;
                  call check_balance if a call fails for balance
            """),
        )
        await agent.aprint_response(input=task, stream=True)


if __name__ == "__main__":
    asyncio.run(
        run_agent(
            "Get the metadata for https://www.youtube.com/watch?v=jNQXAC9IVRw, then "
            "fetch its transcript and summarize what happens, with timestamps."
        )
    )

# More example queries:
"""
- "Download the audio from this podcast episode and give me a timestamped transcript: <link>"
- "List the latest ten videos in this YouTube playlist and summarize each in one line: <playlist URL>"
- "What are the download options and duration for this TikTok, and how much would the file be? <link>"
- "Transcribe this conference talk and pull out every question the audience asked, with timestamps: <link>"
"""
