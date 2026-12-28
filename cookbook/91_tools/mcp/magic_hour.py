"""Preview a product image request or check one Magic Hour project by ID."""

import asyncio
import os
from argparse import ArgumentParser

from agno.agent import Agent

PROMPT = (
    "Create a square 640px product image of a ceramic mug on a warm studio background."
)


async def main(tool: str | None, project_id: str | None) -> None:
    from agno.tools.mcp import MCPTools

    async with MCPTools(
        url="https://mcp.magichour.ai/",
        transport="streamable-http",
        headers={"Authorization": f"Bearer {os.environ['MAGIC_HOUR_API_KEY']}"},
        include_tools=[tool] if tool else None,
        stop_after_tool_call_tools=[tool] if tool else None,
        timeout_seconds=600,
    ) as media:
        if not media.functions:
            raise SystemExit("No matching tools. Check the name and account access.")
        if not tool:
            for name, function in sorted(media.functions.items()):
                print(name, function.description)
            return

        from agno.models.openai import OpenAIResponses

        # Return the provider's project ID and signed links without rewriting them.
        agent = Agent(
            model=OpenAIResponses(id="gpt-6.1-terra", parallel_tool_calls=False),
            tools=[media],
            tool_call_limit=1,
            instructions="""\
Use the selected tool once. Do not retry, even after a timeout.
If checking a project, use the exact supplied project ID.
""",
        )
        request = f"Wait for project {project_id} to finish." if project_id else PROMPT
        result = await agent.arun(request)
        result.raise_for_status()
        if not result.tools:
            raise SystemExit("The agent did not call the selected tool.")
        call = result.tools[0]
        if call.tool_call_error or not call.result:
            raise SystemExit("Check the project in Magic Hour before retrying.")
        print(call.result)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--list", action="store_true", help="List hosted tools.")
    action.add_argument("--create-tool", help="Image creation tool. Uses credits.")
    action.add_argument("--wait-tool", help="Wait tool for an existing image project.")
    parser.add_argument("--project-id", help="Project ID returned by Magic Hour.")
    args = parser.parse_args()
    if bool(args.wait_tool) != bool(args.project_id):
        parser.error("Use --wait-tool and --project-id together.")
    if args.wait_tool and not args.wait_tool.startswith("wait_for_"):
        parser.error("Select a wait_for_ tool from --list.")
    tool = args.create_tool or args.wait_tool
    if not tool and not args.list:
        print(PROMPT)
        print("Preview only. Use --list to inspect the available tools.")
    else:
        if not os.getenv("MAGIC_HOUR_API_KEY"):
            parser.error("Set MAGIC_HOUR_API_KEY to connect.")
        if tool and not os.getenv("OPENAI_API_KEY"):
            parser.error("Set OPENAI_API_KEY to use the selected tool.")
        asyncio.run(main(tool, args.project_id))
