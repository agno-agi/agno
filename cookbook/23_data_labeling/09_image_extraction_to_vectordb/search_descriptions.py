"""
Image Extraction to Vector DB - Basic
=====================================

End-to-end labeling pipeline:
    extract structured fields from images -> embed -> store -> search.

1. An agent extracts an ImageDescription from each image.
2. The description is flattened to a single searchable string.
3. The string is embedded with GeminiEmbedder and stored in LanceDb.
4. We query the index with natural language.

Uses a separate temporary index for each run.
"""

from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, List

from agno.agent import Agent
from agno.knowledge.document import Document
from agno.knowledge.embedder.google import GeminiEmbedder
from agno.media import Image
from pydantic import BaseModel, Field
from rich.pretty import pprint

if TYPE_CHECKING:
    from agno.vectordb.lancedb import LanceDb


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
class ImageDescription(BaseModel):
    subject: str = Field(..., description="The main subject of the image")
    setting: str = Field(..., description="Where the image takes place")
    mood: str = Field(..., description="Overall mood or tone")
    key_objects: List[str] = Field(
        default_factory=list, description="Up to five notable objects"
    )


# ---------------------------------------------------------------------------
# Create Extraction Agent
# ---------------------------------------------------------------------------
extractor = Agent(
    model="google:gemini-3.5-flash",
    instructions="You describe images as structured, search-friendly metadata.",
    output_schema=ImageDescription,
)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def describe(url: str) -> ImageDescription:
    result = extractor.run("Describe this image.", images=[Image(url=url)])
    result.raise_for_status()
    if not isinstance(result.content, ImageDescription):
        raise RuntimeError("Expected a structured image description.")
    return result.content


def to_searchable_text(d: ImageDescription) -> str:
    return (
        f"Subject: {d.subject}. Setting: {d.setting}. Mood: {d.mood}. "
        f"Objects: {', '.join(d.key_objects)}."
    )


def index_images(vector_db: "LanceDb", urls: List[str]) -> None:
    vector_db.create()
    docs: List[Document] = []
    for url in urls:
        description = describe(url)
        docs.append(
            Document(
                name=url,
                content=to_searchable_text(description),
                meta_data={"url": url, "subject": description.subject},
            )
        )
    vector_db.insert(content_hash="image_batch_1", documents=docs)


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    from agno.vectordb.lancedb import LanceDb, SearchType

    urls = [
        "https://agno-public.s3.amazonaws.com/images/krakow_mariacki.jpg",
        "https://www.gstatic.com/webp/gallery/1.jpg",
        "https://storage.googleapis.com/generativeai-downloads/images/generated_elephants_giraffes_zebras_sunset.jpg",
    ]
    with TemporaryDirectory() as directory:
        vector_db = LanceDb(
            uri=directory,
            table_name="data_labeling_images",
            search_type=SearchType.vector,
            embedder=GeminiEmbedder(id="gemini-embedding-001"),
        )
        index_images(vector_db, urls)

        for query in ["a historic city at night", "wildlife on the savanna"]:
            results = vector_db.search(query, limit=2)
            pprint({"query": query, "hits": [r.meta_data for r in results]})
