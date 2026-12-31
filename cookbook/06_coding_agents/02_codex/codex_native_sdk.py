"""Stream one shipping question with the native Codex SDK.

Compare the thread ID and terminal status with codex_basic.py.
"""

import asyncio
import os
from pathlib import Path

from openai_codex import ApprovalMode, AsyncCodex, Sandbox
from openai_codex.types import ReasoningEffort

PROMPT = (
    "Shipping costs 8 dollars below 100 dollars and is free at or above 100 dollars. "
    "What is the shipping fee for an order of exactly 100 dollars? "
    "Answer in one sentence. Do not use tools."
)


async def main() -> None:
    async with AsyncCodex() as codex:
        thread = await codex.thread_start(
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            cwd=str(Path(__file__).resolve().parents[1] / "data" / "sample_project"),
            sandbox=Sandbox.read_only,
            approval_mode=ApprovalMode.deny_all,
        )
        turn = await thread.turn(PROMPT, effort=ReasoningEffort.low)
        status = None
        streamed = False
        answer = None
        async for event in turn.stream():
            payload = event.payload
            if event.method == "item/agentMessage/delta":
                delta = getattr(payload, "delta", "")
                if delta:
                    print(delta, end="", flush=True)
                    streamed = True
            elif event.method == "item/completed" and hasattr(payload, "item"):
                item = payload.item.root
                if item.type == "agentMessage":
                    answer = getattr(item, "text", None)
            elif event.method == "turn/completed" and hasattr(payload, "turn"):
                status = payload.turn.status.value

        if status is None:
            raise SystemExit("Codex closed the stream without a terminal turn.")
        print(f"\nCodex thread: {thread.id} | Status: {status}")
        if status != "completed":
            raise SystemExit("Codex did not complete the turn.")
        if not streamed:
            if not answer:
                raise SystemExit("Codex returned no answer.")
            print(answer)


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=120))
