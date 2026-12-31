"""Index one event note in Gemini File Search and inspect its citations."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    model = Gemini(id="gemini-3.1-pro-preview", timeout=60)
    with TemporaryDirectory() as folder:
        note = Path(folder) / "workshop.txt"
        note.write_text(
            "The mapmaking workshop starts at 10 am in Cedar Hall. "
            "Collect a drawing kit at the front desk before class.",
            encoding="utf-8",
        )

        store = model.create_file_search_store(display_name="Workshop notes")
        if not store.name:
            raise RuntimeError("Gemini returned no store name.")
        print("Created", store.name)
        try:
            operation = model.upload_to_file_search_store(
                file_path=note, store_name=store.name, display_name="Workshop"
            )
            result = model.wait_for_operation(operation, max_wait=60)
            if result.error:
                raise RuntimeError(f"Indexing failed ({result.error}).")

            model.file_search_store_names = [store.name]
            agent = Agent(model=model)
            run = agent.run(
                "Where is the workshop and what should I collect first? Cite the note."
            )
            run.raise_for_status()
            print(run.content)
            if run.citations:
                print(run.citations)
        finally:
            model.delete_file_search_store(store.name, force=True)
