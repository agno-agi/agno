"""Ask Gemini about two lamp documents in a temporary File Search store."""

import asyncio
from pathlib import Path

from agno.agent import Agent
from agno.models.google import Gemini


async def main() -> None:
    documents = Path(__file__).resolve().parent / "documents"
    samples = (documents / "technical_manual.md", documents / "product_brochure.md")
    for path in samples:
        if not path.is_file() or path.is_symlink() or documents.is_symlink():
            raise FileNotFoundError(f"Expected a local sample file at {path}")

    model = Gemini(id="gemini-3.7-flash")
    store = await model.async_create_file_search_store(display_name="Alder lamp")
    if not store.name:
        raise RuntimeError("Gemini returned no store name.")

    try:
        print("Temporary store", store.name)
        for path in samples:
            operation = await model.async_upload_to_file_search_store(
                file_path=path,
                store_name=store.name,
                display_name=path.name,
                mime_type="text/markdown",
                chunking_config={
                    "white_space_config": {
                        "max_tokens_per_chunk": 300,
                        "max_overlap_tokens": 50,
                    }
                },
                custom_metadata=[{"key": "filename", "string_value": path.name}],
            )
            result = await model.async_wait_for_operation(operation, max_wait=300)
            if result.error:
                raise RuntimeError(f"Indexing {path.name} failed: {result.error}")

        for document in await model.async_list_documents(store.name):
            print("Indexed", document.display_name)

        model.file_search_store_names = [store.name]
        agent = Agent(model=model)
        reply = await agent.arun(
            "Which finishes are available for the Alder lamp? "
            "How do I pair it if the light blinks amber? Cite both documents."
        )
        reply.raise_for_status()
        print(reply.content)

        raw = reply.citations.raw if reply.citations else None
        metadata = raw.get("grounding_metadata") if raw else None
        chunks = (metadata or {}).get("grounding_chunks") or []
        sources = set()
        for chunk in chunks:
            context = chunk.get("retrieved_context")
            if not context:
                continue
            title = context.get("title") or context.get("uri")
            if title and title not in sources:
                sources.add(title)
                print("Source", title)
                if context.get("text"):
                    print(context["text"][:150])
        if not sources:
            print(
                "Gemini returned no file citations. Check the answer against the samples."
            )
    finally:
        await model.async_delete_file_search_store(store.name, force=True)


if __name__ == "__main__":
    asyncio.run(main())
