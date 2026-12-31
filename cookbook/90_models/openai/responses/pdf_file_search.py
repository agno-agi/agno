"""Index one recipe PDF for two questions. Uploads, search and storage can incur charges."""

from argparse import ArgumentParser
from contextlib import ExitStack
from os import getenv
from pathlib import Path
from sys import stderr
from time import monotonic, sleep

import httpx
from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from openai import OpenAI

SAMPLE_URL = "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf"


def index_pdf(client: OpenAI, store_id: str, file_id: str) -> None:
    files = client.vector_stores.files
    indexed = files.create(vector_store_id=store_id, file_id=file_id)
    deadline = monotonic() + 120
    while indexed.status == "in_progress":
        sleep(1)
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("PDF indexing exceeded two minutes.")
        indexed = files.retrieve(
            file_id, vector_store_id=store_id, timeout=min(30, remaining)
        )
    if monotonic() > deadline:
        raise TimeoutError("PDF indexing exceeded two minutes.")
    if indexed.status != "completed":
        raise RuntimeError(f"Indexing {indexed.status}: {indexed.last_error}")
    if indexed.id != file_id or indexed.vector_store_id != store_id:
        raise RuntimeError("The index did not match the uploaded file and store.")


def remove_temporary(delete, resource_id: str, failed: list[str]) -> None:
    try:
        result = delete(resource_id)
        if not result.deleted or result.id != resource_id:
            raise RuntimeError("Deletion was not confirmed.")
    except Exception:
        # Keep the original indexing or model error and try the next cleanup.
        failed.append(resource_id)
        print(f"Check your OpenAI project for {resource_id}.", file=stderr)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--index-pdf", type=Path, help="Upload and index a local recipe PDF."
    )
    source.add_argument(
        "--index-sample",
        action="store_true",
        help="Download and index the public Thai recipe PDF.",
    )
    args = parser.parse_args()

    if not getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY to use hosted file search.")
    if args.index_sample:
        download = httpx.get(SAMPLE_URL, timeout=30, follow_redirects=True)
        download.raise_for_status()
        pdf = download.content
    else:
        if args.index_pdf.suffix.lower() != ".pdf" or not args.index_pdf.is_file():
            parser.error("Provide a local recipe PDF.")
        pdf = args.index_pdf.read_bytes()
    if not pdf.startswith(b"%PDF-"):
        parser.error("The input is missing a PDF header.")

    failed: list[str] = []
    with OpenAI(timeout=30, max_retries=0) as client, ExitStack() as cleanup:
        # Expiration limits orphaned storage if the process loses a creation response.
        uploaded = client.files.create(
            file=("recipes.pdf", pdf, "application/pdf"),
            purpose="assistants",
            expires_after={"anchor": "created_at", "seconds": 3600},
        )
        if not getattr(uploaded, "id", None):
            raise RuntimeError("Check OpenAI for an upload with no returned ID.")
        cleanup.callback(remove_temporary, client.files.delete, uploaded.id, failed)
        print("Temporary file", uploaded.id, flush=True)

        store = client.vector_stores.create(
            name="Agno recipe search",
            expires_after={"anchor": "last_active_at", "days": 1},
        )
        if not getattr(store, "id", None):
            raise RuntimeError("Check OpenAI for a vector store with no returned ID.")
        cleanup.callback(
            remove_temporary, client.vector_stores.delete, store.id, failed
        )
        print("Temporary store", store.id, flush=True)
        index_pdf(client, store.id, uploaded.id)

        # Refer to this store directly. Attaching the PDF again would create another index.
        agent = Agent(
            model=OpenAIResponses(id="gpt-6.1-terra", client=client, store=False),
            db=InMemoryDb(),
            add_history_to_context=True,
            tools=[{"type": "file_search", "vector_store_ids": [store.id]}],
            tool_choice="required",
        )
        for question in (
            "Search the indexed PDF and summarize its recipes.",
            "Suggest a recipe from the same PDF and list its ingredients.",
        ):
            reply = agent.run(question)
            reply.raise_for_status()
            print(reply.content)

    if failed:
        raise RuntimeError("Could not confirm deletion of " + ", ".join(failed))
