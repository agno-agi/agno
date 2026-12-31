"""Ask two questions about the same text with a five-minute Gemini cache."""

from pathlib import Path

from agno.agent import Agent
from agno.models.google import Gemini
from google.genai.types import CreateCachedContentConfig

if __name__ == "__main__":
    index = Path(__file__).resolve().parents[3] / "99_docs/INDEX.md"
    models = index.read_text(encoding="utf-8").partition("## Models\n")[2]
    google = models.partition("\n## ")[0].partition("### google\n")[2]
    examples = google.partition("\n### ")[0].strip()
    if not examples:
        raise ValueError("Missing the Google models section of the examples index.")

    model = Gemini(id="gemini-3.7-flash", timeout=60)
    client = model.get_client()
    cache = client.caches.create(
        model=model.id,
        config=CreateCachedContentConfig(contents=examples, ttl="300s"),
    )
    if not cache.name:
        raise RuntimeError("Gemini returned no cache name.")
    print("Created", cache.name)
    try:
        model.cached_content = cache.name
        agent = Agent(model=model)
        for topic in ("Google Search", "URL context"):
            run = agent.run(f"Which Gemini examples teach {topic}? Give two paths.")
            run.raise_for_status()
            print(run.content)
            if run.metrics:
                print("Tokens read from cache", run.metrics.cache_read_tokens)
    finally:
        client.caches.delete(name=cache.name)
