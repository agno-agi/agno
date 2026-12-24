"""Search a manual in a temporary Gemini File Search store."""

from pathlib import Path

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    path = Path(__file__).resolve().parent / "documents" / "technical_manual.md"
    model = Gemini(id="gemini-3.7-flash")
    store = model.create_file_search_store(display_name="Workshop manual")
    try:
        operation = model.upload_to_file_search_store(
            file_path=path,
            store_name=store.name,
            display_name="Workshop manual",
            mime_type="text/markdown",
        )
        result = model.wait_for_operation(operation)
        if result.error:
            raise RuntimeError(f"Indexing failed ({result.error}).")

        model.file_search_store_names = [store.name]
        agent = Agent(model=model)
        response = agent.run(
            "What should I do if the status light blinks amber? Cite the manual."
        )
        print(response.content)
        if response.citations:
            print(response.citations)
    finally:
        model.delete_file_search_store(store.name, force=True)
