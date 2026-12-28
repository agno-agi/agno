"""Read the Agno documentation index and up to three linked pages."""

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    from agno.knowledge.reader.llms_txt_reader import LLMsTxtReader
    from agno.vectordb.chroma import ChromaDb

    store = ChromaDb(collection="agno_docs")
    knowledge = Knowledge(vector_db=store, max_results=3)
    knowledge.insert(
        url="https://docs.agno.com/llms.txt",
        reader=LLMsTxtReader(
            max_urls=3, skip_optional=True, allowed_hosts=["docs.agno.com"]
        ),
    )
    count = store.get_count()
    if not count:
        raise SystemExit("No text indexed. Check the source and OPENAI_API_KEY.")
    print("Indexed chunks:", count)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the documentation before answering.
Use only the retrieved text and say if a detail is missing.""",
    )
    answer = agent.run("What is Agno?")
    answer.raise_for_status()
    if not answer.references:
        raise SystemExit("No passage retrieved.")
    print("Search query:", answer.references[0].query)
    print(answer.content)
