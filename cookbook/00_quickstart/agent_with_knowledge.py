"""Answer a question from the quarterly update bundled with the quickstart."""

from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.vectordb.chroma import ChromaDb
from agno.vectordb.search import SearchType


def build_knowledge() -> Knowledge:
    return Knowledge(
        name="Northstar Chips",
        contents_db=SqliteDb(
            id="quickstart-knowledge-db", db_file="tmp/quickstart/openai/knowledge.db"
        ),
        vector_db=ChromaDb(
            collection="quarterly_update",
            path="tmp/quickstart/openai/knowledge",
            persistent_client=True,
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )


def build_knowledge_agent(knowledge: Knowledge) -> Agent:
    return Agent(
        name="Agent with Knowledge",
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""Search the quarterly update before answering.
Use only the retrieved passages and name the source.
If the answer is missing, say so.""",
    )


if __name__ == "__main__":
    knowledge = build_knowledge()
    report = Path(__file__).parent / "data" / "quarterly_update.md"
    knowledge.insert(path=str(report), skip_if_exists=True)

    agent = build_knowledge_agent(knowledge)
    answer = agent.run("Why did Northstar build up inventory and what risk remains?")
    answer.raise_for_status()
    for call in answer.tools or []:
        print("Tool used", call.tool_name)
    print(answer.content)
