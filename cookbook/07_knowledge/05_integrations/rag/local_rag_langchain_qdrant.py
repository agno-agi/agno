"""Search the bundled coffee guide using LangChain, in-memory Qdrant and Ollama."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.models.ollama import Ollama
    from agno.vectordb.langchaindb import LangChainVectorDb
    from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
    from langchain_qdrant import QdrantVectorStore
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    guide = Path(__file__).resolve().parents[2] / "testing_resources/coffee.md"
    splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=30)
    chunks = splitter.split_text(guide.read_text(encoding="utf-8"))
    store = QdrantVectorStore.from_texts(
        texts=chunks,
        embedding=FastEmbedEmbeddings(model_name="BAAI/bge-small-en-v1.5"),
        location=":memory:",
        collection_name="coffee",
    )
    try:
        retriever = store.as_retriever(search_kwargs={"k": 3})
        knowledge = Knowledge(
            vector_db=LangChainVectorDb(knowledge_retriever=retriever)
        )
        agent = Agent(
            model=Ollama(id="qwen2.5:latest"),
            knowledge=knowledge,
            instructions="""\
Search the coffee guide before answering.
Compare the brewing methods using only details from the guide.""",
        )
        agent.print_response(
            "How does French press brewing differ from pour over?", stream=True
        )
    finally:
        store.client.close()
