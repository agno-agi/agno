"""Collect sources about swimming in the Seine."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.linkup import LinkupTools

    if not environ.get("LINKUP_API_KEY"):
        raise SystemExit("Set LINKUP_API_KEY before running this example.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            LinkupTools(
                api_key=environ["LINKUP_API_KEY"],
                depth="standard",
                output_type="searchResults",
            )
        ],
        instructions="""\
Search Linkup for primary sources. Give each page title, link and one fact it supports.
If you cannot verify a claim, leave it out.
""",
    )
    agent.print_response(
        "How does Paris keep the Seine clean enough for swimming?", stream=True
    )
