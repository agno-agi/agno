"""Index new image URLs without clearing existing descriptions or embeddings."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import local

import httpx
from agno.agent import Agent
from agno.knowledge.content import ContentStatus
from agno.media import Image
from agno.workflow import Step, StepInput, StepOutput, Workflow

from .._db import get_db, get_knowledge
from .._schemas import ImageDescription, to_searchable_text
from .._settings import (
    EXTRACTOR_MODEL_ID,
    FETCH_TIMEOUT_SECONDS,
    IMAGE_URLS,
    INGEST_CONCURRENCY,
)

# Agent runs have mutable state. Each worker reuses its own extractor.
worker = local()


def _init_worker() -> None:
    worker.extractor = Agent(
        name="ImageLabeler",
        model=f"google:{EXTRACTOR_MODEL_ID}",
        instructions="""Describe the image using terms someone might search for.
Write a short caption with concrete nouns, setting and mood.
List one to five subjects, including both specific names and common categories.
Describe the scene, lighting and composition in short phrases.
Add 12 to 20 lowercase tags. For a yellow taxi, include taxi, car and vehicle.""",
        output_schema=ImageDescription,
    )


def _ingest_one(url: str, client: httpx.Client) -> None:
    response = client.get(url)
    response.raise_for_status()
    result = worker.extractor.run(
        "Describe this image.", images=[Image(content=response.content)]
    )
    result.raise_for_status()
    description = result.content
    if not isinstance(description, ImageDescription):
        raise RuntimeError("Expected a structured image description.")

    get_knowledge().insert(
        name=url,
        text_content=to_searchable_text(description),
        metadata={"url": url, **description.model_dump()},
    )


def _indexed_urls() -> set[str]:
    contents, _ = get_knowledge().get_content()
    return {
        item.metadata["url"]
        for item in contents
        if item.status == ContentStatus.COMPLETED
        and item.metadata
        and "url" in item.metadata
    }


def ingest(step_input: StepInput) -> StepOutput:
    """Skip previously indexed URLs and report any incomplete insertions."""
    existing = _indexed_urls()
    pending = [url for url in IMAGE_URLS if url not in existing]
    errors = {}
    with httpx.Client(follow_redirects=True, timeout=FETCH_TIMEOUT_SECONDS) as client:
        with ThreadPoolExecutor(
            max_workers=INGEST_CONCURRENCY, initializer=_init_worker
        ) as pool:
            futures = {pool.submit(_ingest_one, url, client): url for url in pending}
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as exc:
                    errors[futures[future]] = type(exc).__name__

    completed = _indexed_urls()
    for url in pending:
        if url not in completed:
            errors.setdefault(url, "Indexing incomplete")

    return StepOutput(
        content={
            "indexed": len(pending) - len(errors),
            "skipped": len(IMAGE_URLS) - len(pending),
            "failed": len(errors),
            "total": len(IMAGE_URLS),
            "errors": errors,
        }
    )


def create_ingest_workflow() -> Workflow:
    return Workflow(
        id="image-ingest",
        name="Image Ingest",
        description="Describe and index missing images for natural-language search.",
        db=get_db(),
        steps=[Step(name="Ingest", executor=ingest)],
    )
