"""Compare how each strategy splits one guide. Optional strategies need extra packages."""

import argparse
from pathlib import Path

from agno.knowledge.chunking.document import DocumentChunking
from agno.knowledge.chunking.fixed import FixedSizeChunking
from agno.knowledge.chunking.recursive import RecursiveChunking
from agno.knowledge.document import Document

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--size",
        type=int,
        choices=(150, 300, 600),
        default=300,
        help="Target characters for fixed, recursive, document and agentic splitting.",
    )
    parser.add_argument(
        "--markdown", action="store_true", help="Also split by Markdown headings."
    )
    parser.add_argument(
        "--semantic", action="store_true", help="Also use OpenAI embeddings."
    )
    parser.add_argument(
        "--agentic", action="store_true", help="Also ask a model to find breakpoints."
    )
    args = parser.parse_args()

    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    strategies = [
        FixedSizeChunking(chunk_size=args.size, overlap=0),
        RecursiveChunking(chunk_size=args.size),
        DocumentChunking(chunk_size=args.size),
    ]
    if args.markdown:
        from agno.knowledge.chunking.markdown import MarkdownChunking

        strategies.append(MarkdownChunking(split_on_headings=True))
    if args.semantic:
        from agno.knowledge.chunking.semantic import SemanticChunking
        from agno.knowledge.embedder.openai import OpenAIEmbedder

        strategies.append(SemanticChunking(embedder=OpenAIEmbedder(), chunk_size=100))
    if args.agentic:
        from agno.knowledge.chunking.agentic import AgenticChunking

        strategies.append(
            AgenticChunking(model="openai:gpt-6.1-terra", max_chunk_size=args.size)
        )

    text = guide.read_text(encoding="utf-8")
    for strategy in strategies:
        chunks = strategy.chunk(Document(name="Coffee guide", content=text))
        print(f"\n{type(strategy).__name__} produced {len(chunks)} chunks")
        for chunk in chunks[:3]:
            preview = " ".join(chunk.content.split())
            if len(preview) > 80:
                preview = f"{preview[:38]} ... {preview[-38:]}"
            print(f"  {len(chunk.content)} characters — {preview}")
