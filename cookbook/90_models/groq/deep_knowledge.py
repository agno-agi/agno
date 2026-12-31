"""Answer a question by searching three short Agno notes with Groq."""

from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

NOTES = {
    "Indexing": "A knowledge base splits documents into chunks and indexes them in a vector database.",
    "Embeddings": "An embedder converts each chunk and search query into vectors for similarity search.",
    "Retrieval": "Hybrid retrieval combines keyword matches and vector similarity. The agent can search again to fill gaps.",
}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "question",
        nargs="?",
        default="How do indexing, embeddings and hybrid retrieval work together in Agno?",
    )
    parser.add_argument(
        "--session-file",
        type=Path,
        help="Keep chat history in a dedicated SQLite file for follow-up questions.",
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.groq import Groq
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        index = LanceDb(
            uri=f"{directory}/index",
            table_name="agno_notes",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        )
        knowledge = Knowledge(vector_db=index, max_results=1)
        for title, text in NOTES.items():
            knowledge.insert(name=title, text_content=f"{title}: {text}")
        if index.get_count() < len(NOTES):
            raise RuntimeError(
                "Indexing failed. Check the embedding credentials and try again."
            )

        history = args.session_file or Path(directory) / "history.db"
        with closing(SqliteDb(db_file=str(history))) as db:
            agent = Agent(
                name="DeepKnowledge",
                model=Groq(id="openai/gpt-oss-120b"),
                knowledge=knowledge,
                search_knowledge=True,
                tool_call_limit=4,
                db=db,
                session_id="agno-notes",
                add_history_to_context=True,
                num_history_runs=3,
                instructions="""\
Search the notes separately for indexing, embeddings and retrieval.
Use another search if a detail is missing.
Cite each note by title. Say what the notes leave unanswered.
""",
            )
            reply = agent.run(args.question)
            reply.raise_for_status()
            if not reply.tools:
                raise RuntimeError("Groq answered without searching the notes.")
            for call in reply.tools:
                if call.tool_call_error:
                    raise RuntimeError(
                        "The knowledge search failed. Check the index and embedding settings."
                    )
                print("Search:", (call.tool_args or {}).get("query"))
            print(reply.content)
