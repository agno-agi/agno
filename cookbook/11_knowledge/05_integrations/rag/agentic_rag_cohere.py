"""Have Claude search a temporary LanceDB index and rerank matches with Cohere."""

from os import environ
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.models.anthropic import Claude
    from agno.vectordb.lancedb import LanceDb
    from agno.vectordb.search import SearchType

    reranker = CohereReranker(
        api_key=environ["COHERE_API_KEY"], model="rerank-v3.5", candidate_multiplier=3
    )
    with TemporaryDirectory() as folder:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=folder, table_name="concepts", search_type=SearchType.hybrid
            ),
            reranker=reranker,
            max_results=1,
        )
        knowledge.insert_many(
            [
                {
                    "name": "Agents",
                    "text_content": "Agents use a model to choose tools and answer questions.",
                },
                {
                    "name": "Teams",
                    "text_content": "Teams coordinate multiple agents to complete a task.",
                },
                {
                    "name": "Workflows",
                    "text_content": "Workflows run steps that can include agents or functions.",
                },
            ]
        )

        agent = Agent(
            model=Claude(id="claude-sonnet-4-5"),
            knowledge=knowledge,
            search_knowledge=True,
            instructions="""\
Search the concepts before answering.
Use only the result and cite its name.""",
        )
        answer = agent.run("What are agents?")
        answer.raise_for_status()
        if not answer.references or not answer.references[0].references:
            raise SystemExit("No concepts retrieved.")
        source = answer.references[0].references[0]
        print("Source:", source.get("name") if isinstance(source, dict) else source)
        print(answer.content)
