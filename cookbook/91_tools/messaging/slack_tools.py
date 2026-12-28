"""Find a public channel for a documentation question."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    for key in ["SLACK_TOKEN"]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.slack import SlackTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[SlackTools(include_tools=["list_channels"])],
        instructions="""\
List public channels with include_private set to false.
Suggest up to three channels for documentation questions based on their names and IDs.
""",
    )
    agent.print_response("Where could I ask about our documentation?", stream=True)
