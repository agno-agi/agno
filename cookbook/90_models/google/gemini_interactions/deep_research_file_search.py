"""Compare a fictional lamp brochure with public sources using Deep Research.

Gemini stores the background interaction and may charge for indexing and
research. Removing the demo store does not cancel a background task.
"""

from pathlib import Path
from time import sleep

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    brochure = (
        Path(__file__).resolve().parents[1] / "gemini/documents/product_brochure.md"
    )
    if not brochure.is_file():
        raise FileNotFoundError(brochure)
    model = GeminiInteractions(
        search=True,
        url_context=True,
        agent="deep-research-preview-04-2026",
        thinking_summaries="auto",
        agent_max_wait=600,
        timeout=60,
    )
    client = model.get_client()
    stores = client.file_search_stores
    store = stores.create(config={"display_name": "Alder desk lamp"})
    if not store.name:
        raise RuntimeError("Gemini returned no store name.")

    try:
        print("Temporary store", store.name)
        operation = stores.upload_to_file_search_store(
            file_search_store_name=store.name,
            file=brochure,
            config={"display_name": "Alder brochure", "mime_type": "text/markdown"},
        )
        for _ in range(60):
            if operation.done:
                break
            sleep(2)
            operation = client.operations.get(operation)
        if not operation.done:
            raise TimeoutError("The brochure was not indexed in time.")
        if operation.error:
            raise RuntimeError(f"Indexing failed ({operation.error}).")

        model.file_search_store_names = [store.name]
        agent = Agent(model=model)
        print("The brochure is indexed. Deep Research can take several minutes.")
        response = agent.run(
            "Use File Search to find the fictional Alder lamp's controls and finishes. "
            "Compare them with two desk lamps from public manufacturer pages. "
            "Cite the brochure and the two pages separately.",
        )
        response.raise_for_status()
        print(response.content)
    finally:
        stores.delete(name=store.name, config={"force": True})
