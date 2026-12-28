"""Find a curry recipe in a temporary Couchbase scope."""

import argparse
import asyncio
import os
import re
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput

QUESTION = "Which ingredients go into Massaman curry?"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        action="store_true",
        dest="use_async",
        help="Await ingestion and the agent run.",
    )
    parser.add_argument(
        "--pdf", type=Path, help="Use a local text PDF instead of the sample."
    )
    parser.add_argument(
        "--question", default=QUESTION, help="Ask about a dish in the recipe book."
    )
    parser.add_argument(
        "--remove-by",
        choices=["name", "metadata"],
        help="Request filtered deletion before cleanup.",
    )
    parser.add_argument(
        "--large", action="store_true", help="Use 3,072-dimensional embeddings."
    )
    parser.add_argument(
        "--capella",
        action="store_true",
        help="Use COUCHBASE_CONNECTION_STRING for Capella.",
    )
    args = parser.parse_args()
    for key in ("COUCHBASE_USER", "COUCHBASE_PASSWORD", "OPENAI_API_KEY"):
        if not os.getenv(key):
            parser.error(f"Set {key}.")
    connection = "couchbase://127.0.0.1"
    if args.capella:
        connection = os.getenv("COUCHBASE_CONNECTION_STRING", "")
        if not re.fullmatch(r"couchbases://[A-Za-z0-9.-]+", connection):
            parser.error(
                "Set COUCHBASE_CONNECTION_STRING to couchbases:// followed by the cluster hostname."
            )

    source: dict = {"name": "Recipes", "metadata": {"doc_type": "recipe_book"}}
    if args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.vectordb.couchbase import CouchbaseSearch
    from couchbase.auth import PasswordAuthenticator
    from couchbase.exceptions import SearchIndexNotFoundException
    from couchbase.management.search import SearchIndex
    from couchbase.options import ClusterOptions, KnownConfigProfiles

    options = ClusterOptions(
        PasswordAuthenticator(
            os.environ["COUCHBASE_USER"], os.environ["COUCHBASE_PASSWORD"]
        )
    )
    if args.capella:
        options.apply_profile(KnownConfigProfiles.WanDevelopment)
    scope = f"demo_{uuid4().hex}"
    embedder = (
        OpenAIEmbedder(id="text-embedding-3-large", dimensions=3072)
        if args.large
        else OpenAIEmbedder()
    )
    vector_field = {
        "name": "embedding",
        "type": "vector",
        "index": True,
        "dims": embedder.dimensions,
        "similarity": "dot_product",
    }
    owner_field = {
        "name": "user_id",
        "type": "text",
        "index": True,
        "analyzer": "keyword",
    }
    recipe_mapping = {
        "enabled": True,
        "dynamic": False,
        "properties": {
            "embedding": {"enabled": True, "fields": [vector_field]},
            "user_id": {"enabled": True, "fields": [owner_field]},
        },
    }
    index = SearchIndex(
        name="vector_search",
        source_type="gocbcore",
        source_name="recipe_bucket",
        plan_params={"indexPartitions": 1, "numReplicas": 0},
        params={
            "doc_config": {"mode": "scope.collection.type_field", "type_field": "type"},
            "mapping": {
                "default_mapping": {"enabled": False},
                "types": {f"{scope}.recipes": recipe_mapping},
            },
        },
    )
    store = CouchbaseSearch(
        bucket_name="recipe_bucket",
        scope_name=scope,
        collection_name="recipes",
        couchbase_connection_string=connection,
        cluster_options=options,
        search_index=index,
        embedder=embedder,
    )
    with closing(store.cluster):
        manager = store.bucket.collections()
        # A name collision must fail before entering the cleanup block.
        manager.create_scope(scope)
        try:
            print("Temporary scope:", scope)
            indexes = store.scope.search_indexes()

            def wait_for_recipe() -> None:
                for _ in range(60):
                    try:
                        if indexes.get_indexed_documents_count(index.name) > 0:
                            return
                    except SearchIndexNotFoundException:
                        pass
                    time.sleep(1)
                raise TimeoutError("No recipe appeared in the search index.")

            knowledge = Knowledge(vector_db=store, max_results=1)
            agent = Agent(
                model="openai:gpt-6.1-terra",
                knowledge=knowledge,
                search_knowledge=True,
                instructions="""\
Search for the dish by name before answering.
Answer from the retrieved recipe and say when a detail is missing.""",
            )
            if args.use_async:

                async def ask_async() -> RunOutput:
                    cluster = await store.get_async_cluster()
                    try:
                        await knowledge.ainsert(**source, upsert=False)
                        await asyncio.to_thread(wait_for_recipe)
                        return await agent.arun(args.question)
                    finally:
                        await cluster.close()

                answer = asyncio.run(ask_async())
            else:
                knowledge.insert(**source, upsert=False)
                wait_for_recipe()
                answer = agent.run(args.question)

            answer.raise_for_status()
            if not answer.references:
                raise SystemExit(
                    "No recipe retrieved. Check the input and the search service."
                )
            print("Search query:", answer.references[0].query)
            print(answer.content)

            if args.remove_by:
                requested = (
                    store.delete_by_name("Recipes")
                    if args.remove_by == "name"
                    else store.delete_by_metadata(source["metadata"])
                )
                if not requested:
                    raise RuntimeError("Filtered deletion failed.")
                print("Requested deletion by", args.remove_by)
        finally:
            try:
                store.scope.search_indexes().drop_index(index.name)
            except SearchIndexNotFoundException:
                pass
            finally:
                manager.drop_scope(scope)
