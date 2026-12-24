"""Search a receipt image with Gemini multimodal embeddings."""

from pathlib import Path

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    path = cookbook / "07_knowledge/testing_resources/restaurant_invoice.jpeg"

    model = Gemini(id="gemini-3.7-flash")
    store = model.create_file_search_store(
        display_name="Restaurant receipt", embedding_model="models/gemini-embedding-2"
    )
    try:
        operation = model.upload_to_file_search_store(
            file_path=path,
            store_name=store.name,
            display_name="Restaurant receipt",
            mime_type="image/jpeg",
        )
        result = model.wait_for_operation(operation)
        if result.error:
            raise RuntimeError(f"Indexing failed ({result.error}).")

        model.file_search_store_names = [store.name]
        agent = Agent(model=model)
        response = agent.run(
            "List the items and prices on this receipt. What total did the customer pay?"
        )
        print(response.content)
        if response.citations:
            print(response.citations)
    finally:
        model.delete_file_search_store(store.name, force=True)
