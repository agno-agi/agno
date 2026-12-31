"""
Weaviate Upsert
===============

Demonstrates repeated inserts with `skip_if_exists` in Weaviate.
"""

from uuid import uuid4

from agno.knowledge.embedder.sentence_transformer import SentenceTransformerEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.utils.log import set_log_level_to_debug
from agno.vectordb.search import SearchType
from agno.vectordb.weaviate import Distance, VectorIndex, Weaviate


def main() -> None:
    set_log_level_to_debug()
    embedder = SentenceTransformerEmbedder()
    vector_db = Weaviate(
        collection=f"Recipes{uuid4().hex}",
        search_type=SearchType.hybrid,
        vector_index=VectorIndex.HNSW,
        distance=Distance.COSINE,
        embedder=embedder,
        local=True,
    )
    knowledge_base = Knowledge(vector_db=vector_db)
    try:
        knowledge_base.insert(
            url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf"
        )
        print(
            "Knowledge base loaded with PDF content. Loading the same data again will not recreate it."
        )

        knowledge_base.insert(
            url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
            skip_if_exists=True,
        )
    finally:
        vector_db.drop()
        vector_db.get_client().close()


if __name__ == "__main__":
    main()
