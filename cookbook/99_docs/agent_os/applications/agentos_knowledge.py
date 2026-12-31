"""Keep product documentation and FAQs in separate knowledge stores."""

import argparse
from os import environ

import uvicorn
from agno.db.postgres import PostgresDb
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.os import AgentOS
from agno.vectordb.pgvector import PgVector, SearchType
from fastapi import FastAPI


def create_app(*, seed: bool = False) -> FastAPI:
    url = environ["AGENTOS_DEMO_DB_URL"]
    documents_db = PostgresDb(
        db_url=url, id="agno_knowledge_db", knowledge_table="agno_knowledge_contents"
    )
    faq_db = PostgresDb(
        db_url=url, id="agno_faq_db", knowledge_table="agno_faq_contents"
    )

    documents = Knowledge(
        name="documents_knowledge",
        content_db=documents_db,
        vector_db=PgVector(
            db=documents_db,
            table_name="agno_knowledge_vectors",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )
    faq = Knowledge(
        name="faq_knowledge",
        content_db=faq_db,
        vector_db=PgVector(
            db=faq_db,
            table_name="agno_faq_vectors",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )

    if seed:
        documents.insert(
            name="Review policy",
            text_content="Migration guides require a code example for each breaking change.",
            skip_if_exists=True,
        )
        faq.insert(
            name="Release FAQ",
            text_content="Where are release dates published? Check the release calendar.",
            skip_if_exists=True,
        )

    agent_os = AgentOS(
        id="product-knowledge", knowledge=[documents, faq], telemetry=False
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Index two sample notes using paid OpenAI embeddings.",
    )
    uvicorn.run(create_app(seed=parser.parse_args().seed), host="127.0.0.1", port=7777)
