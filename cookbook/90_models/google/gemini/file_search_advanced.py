"""Compare a metadata filter with a search across two temporary Gemini stores."""

from contextlib import ExitStack
from pathlib import Path

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    documents = Path(__file__).resolve().parent / "documents"
    for filename in ("technical_manual.md", "product_brochure.md"):
        if not (documents / filename).is_file():
            raise FileNotFoundError(documents / filename)
    model = Gemini(id="gemini-3.7-flash")
    with ExitStack() as cleanup:
        manual = model.create_file_search_store(display_name="Technical manual")
        if not manual.name:
            raise RuntimeError("Gemini returned no store name.")
        cleanup.callback(model.delete_file_search_store, manual.name, force=True)
        print("Temporary store", manual.name)
        brochure = model.create_file_search_store(display_name="Product brochure")
        if not brochure.name:
            raise RuntimeError("Gemini returned no store name.")
        cleanup.callback(model.delete_file_search_store, brochure.name, force=True)
        print("Temporary store", brochure.name)

        for store, filename, category in (
            (manual, "technical_manual.md", "technical"),
            (brochure, "product_brochure.md", "marketing"),
        ):
            operation = model.upload_to_file_search_store(
                file_path=documents / filename,
                store_name=store.name,
                display_name=store.display_name,
                mime_type="text/markdown",
                chunking_config={
                    "white_space_config": {
                        "max_tokens_per_chunk": 300,
                        "max_overlap_tokens": 50,
                    }
                },
                custom_metadata=[
                    {"key": "type", "string_value": category},
                    {"key": "version", "numeric_value": 2},
                ],
            )
            result = model.wait_for_operation(operation)
            if result.error:
                raise RuntimeError(f"Indexing failed ({result.error}).")
            for document in model.list_documents(store.name):
                print("Indexed", document.display_name)

        model.file_search_store_names = [manual.name, brochure.name]
        model.file_search_metadata_filter = 'type="technical" AND version=2'
        agent = Agent(model=model)
        filtered = agent.run("How do I pair the desk lamp? Cite the technical manual.")
        filtered.raise_for_status()
        print(filtered.content)
        if filtered.citations:
            print(filtered.citations)

        model.file_search_metadata_filter = None
        response = agent.run(
            "Which finishes can I order, and how do I pair the lamp? Cite both sources."
        )
        response.raise_for_status()
        print(response.content)
        if response.citations:
            print(response.citations)
