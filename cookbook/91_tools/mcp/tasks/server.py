"""Serve two sample reports as background MCP tasks over standard I/O."""

import asyncio

from fastmcp import Context, FastMCP
from fastmcp_tasks import TasksExtension
from mcp_types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

mcp = FastMCP("reports")
# Keep the task queue in this server process.
mcp.add_extension(TasksExtension())


@mcp.tool(task=True)
async def generate_report(topic: str, ctx: Context) -> str:
    """Generate a report on a topic. Takes about 20 seconds."""
    # Each step's progress message is the task's status message, which tasks/get reports
    steps = [
        "Collecting data",
        "Analyzing demand",
        "Writing the report",
        "Checking figures",
    ]
    for number, step in enumerate(steps, start=1):
        await ctx.report_progress(number, len(steps), step)
        await asyncio.sleep(5)
    return f"Report on {topic}: demand is up 12% quarter over quarter, led by enterprise customers."


@mcp.tool(task=True)
async def quarterly_report(ctx: Context):
    """Generate the quarterly sales report. Asks the user which quarter, then takes about 15 seconds."""
    # The task returns a form first and receives the answer on its next run.
    responses = ctx.input_responses
    if not responses:
        return InputRequiredResult(
            input_requests={
                "quarter": ElicitRequest(
                    params=ElicitRequestFormParams(
                        message="Which quarter should the sales report cover?",
                        requested_schema={
                            "type": "object",
                            "properties": {
                                "quarter": {
                                    "type": "string",
                                    "enum": ["Q1", "Q2", "Q3", "Q4"],
                                }
                            },
                            "required": ["quarter"],
                        },
                    )
                )
            }
        )
    answer = responses["quarter"]
    if answer.action != "accept":
        return f"No report was generated: the user chose to {answer.action}."
    quarter = answer.content["quarter"]
    await asyncio.sleep(15)
    return f"{quarter} sales report: revenue $4.2M, up 8% on the previous quarter; top region EMEA."


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
