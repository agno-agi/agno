"""Download a public recipe PDF and send its bytes to Claude on Vertex AI."""

if __name__ == "__main__":
    import httpx
    from agno.agent import Agent
    from agno.media import File
    from agno.models.vertexai.claude import Claude

    # Vertex expects document bytes rather than a URL source.
    response = httpx.get(
        "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf", timeout=30
    )
    response.raise_for_status()
    if not response.content.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF from the recipe URL.")

    agent = Agent(model=Claude(id="claude-sonnet-4-6"))
    agent.print_response(
        "Pick one curry from the PDF and list its ingredients and quantities.",
        files=[
            File(
                content=response.content,
                mime_type="application/pdf",
                filename="ThaiRecipes.pdf",
            )
        ],
    )
