"""Ask a tool-capable Foundry deployment to search for recent rail news."""

from os import environ

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.openai.like import OpenAILike
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=OpenAILike(
            id=environ["FOUNDRY_DEPLOYMENT"],
            api_key=environ["FOUNDRY_API_KEY"],
            base_url=environ["FOUNDRY_BASE_URL"],
        ),
        tools=[WebSearchTools()],
        instructions="""\
Search for recent reporting and cite the source of each claim.
If you cannot verify a development, leave it out.
""",
    )
    agent.print_response(
        "What are two recent developments in rail travel in France?", stream=True
    )
