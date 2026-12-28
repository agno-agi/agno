"""Search for one birthday GIF and print its link."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    for key in ["GIPHY_API_KEY"]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.giphy import GiphyTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[GiphyTools(limit=1)],
        instructions="""\
Search once for a birthday greeting. Return the link from the search result.
If there is no match, say so.
""",
    )
    agent.print_response("Find a birthday greeting with balloons.", stream=True)
