"""Find a place to review documentation without creating a task."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    for key in ["CLICKUP_API_KEY", "MASTER_SPACE_ID"]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.clickup import ClickUpTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ClickUpTools(include_tools=["list_spaces"])],
        instructions="""\
List the workspace spaces and IDs. Suggest a place to review documentation based on its name.
If no space fits, say so.
""",
    )
    agent.print_response(
        "Where could our team track documentation reviews?", stream=True
    )
