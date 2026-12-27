"""Search multilingual product notes with local sentence embeddings and a reranker."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

PRODUCT_NOTES = {
    "English": (
        "Organic skincare for sensitive skin with aloe vera and chamomile.",
        "New makeup trends focus on bold colors and innovative techniques.",
    ),
    "German": (
        "Bio-Hautpflege für empfindliche Haut mit Aloe Vera und Kamille.",
        "Neue Make-up-Trends setzen auf kräftige Farben und innovative Techniken.",
    ),
    "Spanish": (
        "Cuidado de la piel orgánico para piel sensible con aloe vera y manzanilla.",
        "Las nuevas tendencias de maquillaje se centran en colores vivos y técnicas innovadoras.",
    ),
    "Chinese": (
        "针对敏感肌专门设计的天然有机护肤产品",
        "新的化妆趋势注重鲜艳的颜色和创新的技巧",
    ),
    "Japanese": (
        "敏感肌のために特別に設計された天然有機スキンケア製品",
        "新しいメイクのトレンドは鮮やかな色と革新的な技術に焦点を当てています",
    ),
}


def main() -> None:
    from agno.knowledge.embedder.sentence_transformer import SentenceTransformerEmbedder
    from agno.knowledge.reranker.sentence_transformer import SentenceTransformerReranker
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="products",
                embedder=SentenceTransformerEmbedder(
                    id="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
                ),
            ),
            reranker=SentenceTransformerReranker(
                model="BAAI/bge-reranker-v2-m3", top_n=5
            ),
        )
        for language, notes in PRODUCT_NOTES.items():
            for topic, note in zip(("skincare", "makeup"), notes):
                knowledge.insert(
                    name=f"{language} {topic}",
                    text_content=note,
                    metadata={"language": language},
                )

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=True,
            instructions="""\
Search the product notes before answering.
Quote the relevant phrases in their original language and explain them in English.
""",
        )
        agent.print_response(
            "Which ingredients recur in the sensitive skin notes across languages?",
            stream=True,
        )


if __name__ == "__main__":
    main()
