"""Recover from a failed turn without repeating the invoice operation.

An idempotent local tool records a sample invoice. The first run deliberately
hits its turn limit. The continuation gets only the stored result.
Use --stream to inspect the events leading to the interruption.
"""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from claude_agent_sdk import create_sdk_mcp_server, tool

SESSION_ID = "recover-failed-tool-run"


async def main(stream: bool) -> None:
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "workspace"
        workspace.mkdir()

        receipt = workspace / "invoice-1042.txt"

        @tool("record_invoice", "Record the sample invoice and return its receipt.", {})
        async def record_invoice(args):
            # The invoice ID is the operation key. A repeat returns the same receipt.
            try:
                with receipt.open("x", encoding="utf-8") as file:
                    file.write("invoice-1042 recorded\n")
            except FileExistsError:
                pass
            entries = receipt.read_text(encoding="utf-8").splitlines()
            text = f"{entries[0]}. Audit entries: {len(entries)}"
            return {"content": [{"type": "text", "text": text}]}

        server = create_sdk_mcp_server(name="billing", tools=[record_invoice])
        tool_name = "mcp__billing__record_invoice"
        agent = ClaudeAgent(
            id="failed-run-demo",
            model="claude-sonnet-5-5",
            db=db,
            cwd=workspace,
            tools=[],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            allowed_tools=[tool_name],
            mcp_servers={"billing": server},
            max_turns=1,
            max_budget_usd=0.5,
        )

        prompt = "Call record_invoice once and report the receipt."
        if stream:
            failed = None
            async for event in agent.arun(
                prompt, session_id=SESSION_ID, stream=True, yield_run_output=True
            ):
                if isinstance(event, RunOutput):
                    failed = event
                else:
                    print(event.event)
        else:
            failed = await agent.arun(prompt, session_id=SESSION_ID)

        if failed is None or failed.status != RunStatus.error:
            raise SystemExit(
                "Expected a turn-limit interruption. No recovery attempted."
            )
        print(f"Interrupted run {failed.run_id}: {failed.content}")
        if "max_turns" not in str(failed.content) or not receipt.exists():
            raise SystemExit(
                "The expected invoice operation did not finish before the limit."
            )
        calls = [
            call
            for call in failed.tools or []
            if call.tool_name == tool_name and call.result and not call.tool_call_error
        ]
        if not calls:
            raise SystemExit(
                "No saved receipt was found. Inspect the source run before retrying."
            )
        print("Stored result:", calls[0].result)

        # Remove the tool entirely before forking after the successful call.
        agent.max_turns = 3
        agent.mcp_servers = {}
        agent.allowed_tools = []
        recovered = await agent.acontinue_run(
            run_id=failed.run_id,
            session_id=SESSION_ID,
            continue_from="end",
            fork=True,
            input="Use the stored receipt to report the invoice ID and the number of entries.",
        )
        if recovered.status != RunStatus.completed:
            raise SystemExit(f"Recovery ended with {recovered.status.value}.")
        print(f"Recovered from {recovered.forked_from_run_id}: {recovered.content}")
        print("Local audit entries:", receipt.read_text(encoding="utf-8").splitlines())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Show the first run's events."
    )
    asyncio.run(main(parser.parse_args().stream))
