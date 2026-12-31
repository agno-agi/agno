"""Index a curry recipe in Elasticsearch and ask the agent when to add basil."""

from argparse import ArgumentParser
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, help="Use a local Thai recipe PDF instead")
    args = parser.parse_args()
    if args.pdf and (not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf"):
        parser.error("--pdf must point to a PDF file")

    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.elasticsearch import Elasticsearch

    vector_db = Elasticsearch(
        index_name=f"curry-{uuid4().hex}", url="http://127.0.0.1:9200"
    )
    with ExitStack() as cleanup:
        cleanup.callback(vector_db.close)
        if vector_db.exists():
            raise RuntimeError("This index already exists. Run again for a fresh name.")
        print(f"Temporary index: {vector_db.index_name}")
        knowledge = Knowledge(vector_db=vector_db)
        cleanup.callback(vector_db.drop)

        if args.pdf:
            knowledge.insert(name="Thai recipes", path=str(args.pdf))
        else:
            knowledge.insert(
                name="Green curry",
                text_content=(
                    "Simmer green curry paste and vegetables in coconut milk. "
                    "Take the pan off the heat before stirring in Thai basil."
                ),
            )
        if not vector_db.count():
            raise RuntimeError("No recipe indexed. Check the input and embeddings.")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            instructions="""\
Search the recipes and name the source you use.
If it does not mention basil, say so.""",
        )
        agent.print_response("When do I add basil to green curry?", stream=True)
