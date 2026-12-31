"""Give an agent one web page and a PDF loaded directly from a URL."""

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    from agno.knowledge.reader.website_reader import WebsiteReader
    from agno.vectordb.qdrant import Qdrant

    index = Qdrant(collection="web_readers", location=":memory:")
    knowledge = Knowledge(vector_db=index)

    # public_only fetches a single page without crawling its links.
    knowledge.insert(
        name="Agno Docs",
        url="https://docs.agno.com",
        reader=WebsiteReader(allowed_hosts=["docs.agno.com"], public_only=True),
    )
    pages = index.get_count()
    if not pages:
        raise SystemExit("No website content indexed. Check the URL and embedding key.")

    # Knowledge selects the PDF reader from the URL.
    knowledge.insert(
        name="Recipes",
        url="https://agno-public.s3.amazonaws.com/recipes/thai_recipes_short.pdf",
    )
    if index.get_count() == pages:
        raise SystemExit("No PDF content indexed. Check the URL and PDF reader.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
    )
    agent.print_response("What is Agno? Cite the source.", stream=True)
    agent.print_response(
        "What Thai recipes are available? Cite the source.", stream=True
    )
