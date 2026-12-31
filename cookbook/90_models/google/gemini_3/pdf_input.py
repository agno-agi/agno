"""Find a recipe and its ingredients in a public PDF."""

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

doc_reader = Agent(name="Document Reader", model=Gemini(id="gemini-3.7-flash"))

if __name__ == "__main__":
    recipes = File(
        url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
        mime_type="application/pdf",
    )
    doc_reader.print_response(
        "Pick one curry recipe and list its ingredients. Give the page number.",
        files=[recipes],
        stream=True,
    )
