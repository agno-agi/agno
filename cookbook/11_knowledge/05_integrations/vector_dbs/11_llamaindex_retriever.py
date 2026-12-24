"""Ask an Agno agent to search a LlamaIndex retriever over a local text file."""

import argparse
import asyncio
from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        action="store_true",
        dest="use_async",
        help="Await the Agno agent run.",
    )
    parser.add_argument(
        "--essay",
        type=Path,
        help="Ask about 'low end eats the high end' in a local essay.",
    )
    args = parser.parse_args()

    if args.essay:
        source = args.essay
        question = "What does 'low end eats the high end' mean in this essay?"
    else:
        source = (
            Path(__file__).resolve().parents[2]
            / "testing_resources"
            / "state_of_the_union.txt"
        )
        question = "When was the State of the Union first broadcast on radio and on television?"

    if source.suffix.lower() != ".txt" or not source.is_file():
        parser.error("Use a local UTF-8 text file.")

    from agno.vectordb.llamaindex import LlamaIndexVectorDb
    from llama_index.core import Document, VectorStoreIndex
    from llama_index.core.node_parser import SentenceSplitter
    from llama_index.core.retrievers import VectorIndexRetriever
    from llama_index.embeddings.openai import OpenAIEmbedding

    document = Document(
        text=source.read_text(encoding="utf-8"), metadata={"source": source.name}
    )
    # Count words for this short example.
    splitter = SentenceSplitter(chunk_size=130, chunk_overlap=10, tokenizer=str.split)
    index = VectorStoreIndex.from_documents(
        [document],
        transformations=[splitter],
        embed_model=OpenAIEmbedding(model="text-embedding-3-small"),
    )
    retriever = VectorIndexRetriever(index=index, similarity_top_k=1)
    knowledge = Knowledge(vector_db=LlamaIndexVectorDb(knowledge_retriever=retriever))
    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the text for the key phrase in the question.
Answer in one sentence using only the retrieved passage.""",
    )
    answer = (
        asyncio.run(agent.arun(question)) if args.use_async else agent.run(question)
    )
    answer.raise_for_status()
    if not answer.references:
        raise SystemExit("No passage retrieved. Check the retriever and search query.")
    print("Source:", source.name)
    print("Search query:", answer.references[0].query)
    print(answer.content)
