"""
MCP Task Among Parallel Tool Calls
=============================

One model response calls three tools at once: an MCP tool the server runs as a task, an
async tool that reports its progress with report_tool_progress, and a plain async tool.
The stream shows each call's ToolCallUpdated events before that call's ToolCallCompleted.

Run it on each provider:

    python parallel_calls.py openai
    python parallel_calls.py anthropic
    python parallel_calls.py gemini

Requires: pip install 'agno[mcp-tasks]' and the provider's API key.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.run.agent import (
    ModelRequestStartedEvent,
    RunOutput,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
    ToolCallUpdatedEvent,
)
from agno.tools import report_tool_progress
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters

MODELS = {
    "openai": "openai:gpt-6.1-terra",
    "anthropic": "anthropic:claude-sonnet-5-5",
    "gemini": "google:gemini-3.7-flash",
}

# ---------------------------------------------------------------------------
# Create Tools
# ---------------------------------------------------------------------------


async def check_inventory(region: str) -> str:
    """Check warehouse stock in a region. Takes a few seconds.

    Args:
        region: The region to check, such as "EMEA".
    """
    for step, warehouse in enumerate(["north", "central", "south"], start=1):
        report_tool_progress(
            status="working",
            message=f"Checking the {warehouse} warehouse",
            data={"step": step, "of": 3},
        )
        await asyncio.sleep(1)
    return f"{region}: 1,240 units in stock across 3 warehouses."


async def get_exchange_rate(currency: str) -> str:
    """Get today's exchange rate from US dollars.

    Args:
        currency: The currency code, such as "EUR".
    """
    await asyncio.sleep(0.5)
    return f"1 USD = 0.92 {currency}"


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------


async def run_agent(provider: str) -> None:
    async with MCPTools(
        transport="stdio",
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[str(Path(__file__).with_name("server.py").resolve())],
        ),
        enable_tasks=True,
        include_tools=["generate_report"],
        timeout_seconds=10,
        task_timeout_seconds=120,
    ) as report_tools:
        agent = Agent(
            model=MODELS[provider],
            tools=[report_tools, check_inventory, get_exchange_rate],
            instructions="Call every tool the user asks for in the same turn, all at once.",
        )
        request = 0
        async for event in agent.arun(
            "In one go, call all three tools at once: generate a report on cloud storage demand, "
            "check inventory in EMEA, and get the EUR exchange rate. Then summarize the three results.",
            stream=True,
            stream_events=True,
            yield_run_output=True,
        ):
            if isinstance(event, ModelRequestStartedEvent):
                request += 1
            elif isinstance(event, ToolCallStartedEvent):
                print(f"[model request {request}] started {event.tool.tool_name}")
            elif isinstance(event, ToolCallUpdatedEvent):
                progress = event.tool.progress or {}
                print(
                    f"  update {event.tool.tool_name}: {progress.get('status')} {progress.get('message') or ''}"
                )
            elif isinstance(event, ToolCallCompletedEvent):
                print(f"  completed {event.tool.tool_name}: {event.tool.result}")
            elif isinstance(event, RunOutput):
                print(f"\nStatus: {event.status}")
                for tool in event.tools or []:
                    print(f"  {tool.tool_name}: last progress {tool.progress}")
                print(f"\n{event.content}")


if __name__ == "__main__":
    provider = sys.argv[1] if len(sys.argv) > 1 else "openai"
    if provider not in MODELS:
        raise SystemExit("Choose openai, anthropic or gemini.")
    asyncio.run(run_agent(provider))
