"""Count the Confluence spaces visible to your account."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    for key in ["CONFLUENCE_URL", "CONFLUENCE_USERNAME", "CONFLUENCE_API_KEY"]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.confluence import ConfluenceTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ConfluenceTools(include_tools=["get_all_space_detail"])],
        instructions="""\
Retrieve the visible spaces once. Report the total, then show their names and keys.
If access fails, explain the error instead of reporting zero spaces.
""",
    )
    agent.print_response("Which Confluence spaces can I read?", stream=True)
