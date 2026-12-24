"""Read a cookbook from a public PDF URL."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.media import File
    from agno.models.anthropic import Claude

    agent = Agent(model=Claude(id="claude-sonnet-4-6"))

    agent.print_response(
        "Name one recipe from the PDF and list its ingredients with quantities.",
        files=[
            File(
                url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
                mime_type="application/pdf",
            )
        ],
        stream=True,
    )
