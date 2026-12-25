"""Find the cappuccino recipe in a Markdown guide."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--headings", action="store_true", help="Start a new chunk at each heading."
    )
    args = parser.parse_args()

    from agno.knowledge.reader.markdown_reader import MarkdownReader
    from agno.vectordb.chroma import ChromaDb

    if args.headings:
        from agno.knowledge.chunking.markdown import MarkdownChunking

        reader = MarkdownReader(
            chunking_strategy=MarkdownChunking(split_on_headings=True)
        )
    else:
        reader = MarkdownReader()

    guide = Path(__file__).resolve().parents[2] / "testing_resources/coffee.md"
    store = ChromaDb(collection="coffee")
    knowledge = Knowledge(vector_db=store, max_results=2)
    knowledge.insert(path=str(guide), reader=reader)
    count = store.get_count()
    if not count:
        raise SystemExit("No text indexed. Check the source and OPENAI_API_KEY.")
    print("Indexed chunks:", count)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the coffee guide before answering.
Use only the retrieved text and say if a detail is missing.""",
    )
    answer = agent.run("What goes into a cappuccino and what size is it?")
    answer.raise_for_status()
    if not answer.references:
        raise SystemExit("No passage retrieved.")
    print("Search query:", answer.references[0].query)
    print(answer.content)
