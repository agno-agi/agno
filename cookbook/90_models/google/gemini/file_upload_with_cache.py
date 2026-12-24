"""Ask two questions about one uploaded file using a five-minute Gemini cache.

This uses the Gemini Files API and explicit caching. Uploads, caching and
model requests can incur charges. Each run creates its own resources.
"""

from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from time import sleep

from agno.agent import Agent
from agno.models.google import Gemini
from google.genai.types import CreateCachedContentConfig, FileState

if __name__ == "__main__":
    # Only send the Knowledge section of the public examples index.
    index = Path(__file__).resolve().parents[3] / "99_docs/INDEX.md"
    section = index.read_text(encoding="utf-8").partition("## Knowledge\n")[2]
    examples = section.partition("\n## ")[0].strip()
    if not examples:
        raise ValueError("The index has no Knowledge section.")

    model = Gemini(id="gemini-3.7-flash", timeout=60)
    client = model.get_client()
    with ExitStack() as cleanup:
        uploaded = client.files.upload(
            file=BytesIO(examples.encode("utf-8")),
            config={"mime_type": "text/plain", "display_name": "Knowledge examples"},
        )
        if not uploaded.name:
            raise RuntimeError("Gemini returned no file name.")
        name = uploaded.name
        cleanup.callback(client.files.delete, name=name)
        print("Temporary upload", name)

        for _ in range(30):
            if uploaded.state != FileState.PROCESSING:
                break
            sleep(1)
            uploaded = client.files.get(name=name)
        if uploaded.state != FileState.ACTIVE:
            raise RuntimeError(f"Upload did not become active ({uploaded.state}).")

        cache = client.caches.create(
            model=model.id,
            config=CreateCachedContentConfig(contents=uploaded, ttl="300s"),
        )
        if not cache.name:
            raise RuntimeError("Gemini returned no cache name.")
        cleanup.callback(client.caches.delete, name=cache.name)
        print("Temporary cache", cache.name)

        model.cached_content = cache.name
        agent = Agent(model=model)
        for question in (
            "Which example shows custom chunking? Give the script path.",
            "Which example uses a custom retriever? Give the script path.",
        ):
            response = agent.run(question)
            response.raise_for_status()
            print(response.content)
            if response.metrics:
                print("Tokens read from cache", response.metrics.cache_read_tokens)
