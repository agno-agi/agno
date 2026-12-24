"""Ask Agno to search a Chroma index built with LangChain."""

import argparse
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.langchaindb import LangChainVectorDb

QUESTION = "When was the State of the Union first broadcast on radio and on television?"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        action="store_true",
        dest="use_async",
        help="Await the Agno agent run.",
    )
    parser.add_argument(
        "--vectorstore",
        action="store_true",
        help="Let Agno create the retriever from the vector store.",
    )
    args = parser.parse_args()

    from langchain_chroma import Chroma
    from langchain_openai import OpenAIEmbeddings
    from langchain_text_splitters import CharacterTextSplitter

    source = (
        Path(__file__).resolve().parents[2]
        / "testing_resources"
        / "state_of_the_union.txt"
    )
    splitter = CharacterTextSplitter(chunk_size=1000, chunk_overlap=0)
    passages = splitter.create_documents(
        [source.read_text(encoding="utf-8")], metadatas=[{"source": source.name}]
    )
    embeddings = OpenAIEmbeddings(
        model="text-embedding-3-small", check_embedding_ctx_length=False
    )
    with TemporaryDirectory() as folder:
        Chroma.from_documents(passages, embeddings, persist_directory=folder)
        print("Passages indexed by LangChain:", len(passages))

        # Agno searches the existing collection. LangChain owns ingestion.
        index = Chroma(embedding_function=embeddings, persist_directory=folder)
        if args.vectorstore:
            store = LangChainVectorDb(vectorstore=index, search_kwargs={"k": 1})
        else:
            retriever = index.as_retriever(search_kwargs={"k": 1})
            store = LangChainVectorDb(knowledge_retriever=retriever)

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=Knowledge(vector_db=store),
            search_knowledge=True,
            instructions="""\
Search for the broadcast history of the State of the Union.
Use only the retrieved passage and include the year for each medium.""",
        )
        answer = (
            asyncio.run(agent.arun(QUESTION)) if args.use_async else agent.run(QUESTION)
        )
        answer.raise_for_status()
        if not answer.references:
            raise SystemExit(
                "No passage retrieved. Check the retriever and the search query."
            )
        print("Search query:", answer.references[0].query)
        print(answer.content)
