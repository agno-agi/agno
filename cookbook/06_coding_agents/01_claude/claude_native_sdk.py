"""Stream one shipping question with the native Claude Agent SDK.

Compare the session ID and terminal message with claude_basic.py.
"""

import asyncio
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from claude_agent_sdk.types import StreamEvent

PROMPT = (
    "Shipping costs 8 dollars below 100 dollars and is free at or above 100 dollars. "
    "What is the shipping fee for an order of exactly 100 dollars? "
    "Answer in one sentence. Do not use tools."
)


def build_options() -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        cwd=Path(__file__).resolve().parents[1] / "data" / "sample_project",
        tools=[],
        setting_sources=[],
        strict_mcp_config=True,
        include_partial_messages=True,
    )


async def main() -> None:
    options = build_options()
    result = None
    streamed = False
    async for message in query(prompt=PROMPT, options=options):
        if isinstance(message, StreamEvent):
            delta = message.event.get("delta", {})
            if delta.get("type") == "text_delta" and delta.get("text"):
                print(delta["text"], end="", flush=True)
                streamed = True
        elif isinstance(message, ResultMessage):
            result = message

    if result is None:
        raise SystemExit("Claude closed the stream without a result.")
    print(f"\nClaude session: {result.session_id} | Status: {result.subtype}")
    if result.is_error or result.subtype != "success":
        raise SystemExit("Claude did not complete the turn.")
    if not streamed:
        if not result.result:
            raise SystemExit("Claude returned no answer.")
        print(result.result)


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=120))
