"""Run a report in a workflow step using a background MCP task."""

import asyncio
import os
import sys
from pathlib import Path

from agno.agent import Agent
from agno.run.agent import RunOutput
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow
from mcp import StdioServerParameters


async def main() -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py").resolve())],
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        enable_tasks=True,
        include_tools=["generate_report"],
        timeout_seconds=10,
        task_timeout_seconds=120,
    ) as reports:
        if not reports.functions:
            raise SystemExit("Report tool unavailable. Check the MCP task server.")
        analyst = Agent(
            name="Report Analyst",
            model="openai:gpt-6.1-terra",
            tools=[reports],
            tool_call_limit=1,
            instructions="""\
Call generate_report once. Summarize the sample data in one sentence.
Include the reported change in demand and its main driver.""",
        )
        workflow = Workflow(
            name="Report Workflow", steps=[Step(name="Report", agent=analyst)]
        )
        result = await workflow.arun("Generate a report on cloud storage demand.")
        result.raise_for_status(expected_steps=["Report"])
        runs = result.step_executor_runs
        if not runs or not isinstance(runs[0], RunOutput):
            raise SystemExit("Missing analyst run.")
        report = runs[0]
        if not report.tools or any(call.tool_call_error for call in report.tools):
            raise SystemExit("The report task failed or was skipped.")
        print(result.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    asyncio.run(main())
