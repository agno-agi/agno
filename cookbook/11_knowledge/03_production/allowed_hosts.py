"""Restrict a website reader to a single public documentation host."""

from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reader.website_reader import WebsiteReader
    from agno.vectordb.lancedb import LanceDb

    reader = WebsiteReader(allowed_hosts=["docs.agno.com"], public_only=True)
    print("Allowed hosts", reader.allowed_hosts)

    # This unrelated public example domain is outside the allowlist.
    blocked = reader.read("https://example.org/")
    print(f"Documents from the excluded host: {len(blocked)}")

    with TemporaryDirectory() as folder:
        knowledge = Knowledge(vector_db=LanceDb(uri=folder, table_name="docs"))
        knowledge.insert(name="Agno Docs", url="https://docs.agno.com/", reader=reader)
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            instructions="""\
Search the documentation and answer only from the retrieved page.
If the page does not answer the question, say so.
""",
        )
        agent.print_response("What is Agno?", stream=True)
