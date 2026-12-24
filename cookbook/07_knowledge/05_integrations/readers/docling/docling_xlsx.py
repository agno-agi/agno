"""Use a Docling HTML export to answer questions about a product catalog."""

from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    from agno.knowledge.reader.docling_reader import DoclingReader
    from agno.vectordb.qdrant import Qdrant

    products = (
        Path(__file__).resolve().parents[3] / "testing_resources/sample_products.xlsx"
    )
    index = Qdrant(collection="products", location=":memory:")
    knowledge = Knowledge(vector_db=index)
    knowledge.insert(
        name="Products",
        path=str(products),
        reader=DoclingReader(output_format="html"),
    )
    if not index.get_count():
        raise SystemExit(
            "No products indexed. Check the Docling conversion and embedding key."
        )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
    )
    agent.print_response(
        "Which products cost less than $100? Include their prices.", stream=True
    )
