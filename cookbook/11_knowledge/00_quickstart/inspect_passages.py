"""See how chunk size changes the passage you find for a coffee question."""

from pathlib import Path

from agno.knowledge.chunking.recursive import RecursiveChunking
from agno.knowledge.reader.markdown_reader import MarkdownReader

if __name__ == "__main__":
    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    topic = "Cold Brew"

    for size in (160, 300):
        reader = MarkdownReader(chunking_strategy=RecursiveChunking(chunk_size=size))
        passages = reader.read(guide)
        print(f"\n{len(passages)} passages with a target size of {size} characters")
        for passage in passages:
            if topic.casefold() in passage.content.casefold():
                print(passage.content.strip())
