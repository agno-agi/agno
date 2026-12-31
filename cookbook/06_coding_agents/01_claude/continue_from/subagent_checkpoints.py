"""Fork after a sales analyst returns its answer.

The nested Read result appears in the tool history. Use the top-level
Agent result as the checkpoint, then continue without delegating again.
"""

import asyncio
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.os.checkpoints import list_run_checkpoints
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions

SESSION_ID = "subagent-checkpoints"


async def main() -> None:
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "workspace"
        workspace.mkdir()
        sales = workspace / "sales.csv"
        sales.write_text(
            "region,amount\nnorth,120\nsouth,80\neast,200\n", encoding="utf-8"
        )
        analyst = AgentDefinition(
            description="Counts sales and sums their amounts.",
            prompt=f"Read {sales}. Report the row count excluding the header and sum the amounts.",
            tools=["Read"],
            model="sonnet",
        )
        agent = ClaudeAgent(
            id="subagent-checkpoint-demo",
            model="claude-sonnet-5-5",
            db=db,
            cwd=workspace,
            tools=["Agent", "Read"],
            allowed_tools=["Agent", "Read"],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            system_prompt="Delegate the review and file reading to sales-analyst.",
            options=ClaudeAgentOptions(agents={"sales-analyst": analyst}),
        )

        source = None
        async for event in agent.arun(
            "Delegate sales.csv to sales-analyst. Wait for its result and report the totals.",
            session_id=SESSION_ID,
            stream=True,
            yield_run_output=True,
        ):
            if isinstance(event, RunOutput):
                source = event
        if source is None or source.status != RunStatus.completed:
            raise SystemExit("The sales review did not finish.")
        print("Source answer:", source.content)

        # Message indexes count from one. Only complete top-level batches qualify.
        checkpoints = {row["message_index"] for row in list_run_checkpoints(source)}
        tools = {tool.tool_call_id: tool for tool in source.tools or []}
        boundary = None
        for index, message in enumerate(source.messages or [], start=1):
            if message.role != "tool":
                continue
            call = tools.get(message.tool_call_id)
            if call is None:
                continue
            print(
                f"Message {index}: {call.tool_name}, checkpoint={index in checkpoints}"
            )
            if (
                call.tool_name in ("Agent", "Task")
                and index in checkpoints
                and not call.tool_call_error
            ):
                boundary = index
        if boundary is None:
            raise SystemExit(
                "No completed delegation checkpoint. Check the agent's tool history."
            )

        agent.tools = []
        agent.allowed_tools = []
        agent.options = None
        branch = await agent.acontinue_run(
            run_id=source.run_id,
            session_id=SESSION_ID,
            continue_from=boundary,
            fork=True,
            input="Use the analyst's result to compute the average sale.",
        )
        if branch.status != RunStatus.completed:
            raise SystemExit(f"The branch ended with {branch.status.value}.")
        print(
            f"Branch from message {branch.forked_from_message_index}: {branch.content}"
        )


if __name__ == "__main__":
    asyncio.run(main())
