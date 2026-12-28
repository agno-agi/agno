"""Inspect the Python chunks behind Workflow.run using characters or lines."""

import argparse
from inspect import getsource
from io import StringIO
from textwrap import dedent
from typing import Sequence

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lines", action="store_true", help="Count lines instead of characters."
    )
    args = parser.parse_args()

    from agno.knowledge.chunking.code import CodeChunking
    from agno.knowledge.reader.text_reader import TextReader
    from agno.workflow import Workflow
    from chonkie.tokenizer import WordTokenizer

    class LineTokenizer(WordTokenizer):
        """Reuse Chonkie's vocabulary and preserve line endings."""

        def tokenize(self, text: str) -> list[str]:
            return text.splitlines(keepends=True)

        def decode(self, tokens: Sequence[int]) -> str:
            return "".join(self.vocab[token] for token in tokens)

        def count_tokens(self, text: str) -> int:
            return len(self.tokenize(text))

    strategy = CodeChunking(
        language="python",
        tokenizer=LineTokenizer() if args.lines else "character",
        chunk_size=20 if args.lines else 500,
    )
    reader = TextReader(chunking_strategy=strategy)
    source = dedent(getsource(Workflow.run))
    chunks = reader.read(StringIO(source), name="Workflow.run")
    if not chunks:
        raise SystemExit(
            "No code chunks. Check the Python grammar and Chonkie installation."
        )

    print(f"Workflow.run produced {len(chunks)} chunks")
    for chunk in chunks:
        lines = chunk.content.splitlines()
        preview = " ".join(chunk.content.split())[:70]
        print(f"Chunk {chunk.meta_data['chunk']} ({len(lines)} lines): {preview}")
