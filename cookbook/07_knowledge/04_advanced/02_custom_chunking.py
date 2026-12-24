"""Split a handbook into paragraphs and keep the source metadata on each chunk."""

from agno.knowledge.chunking.strategy import ChunkingStrategy
from agno.knowledge.document import Document


class ParagraphChunking(ChunkingStrategy):
    def chunk(self, document: Document) -> list[Document]:
        chunks = []
        for paragraph in document.content.split("\n\n"):
            if not paragraph.strip():
                continue
            index = len(chunks)
            chunks.append(
                Document(
                    id=self._generate_chunk_id(document, index, paragraph),
                    name=document.name,
                    content=paragraph.strip(),
                    meta_data={**document.meta_data, "paragraph": index + 1},
                )
            )
        return chunks


if __name__ == "__main__":
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reader.text_reader import TextReader
    from agno.vectordb.qdrant import Qdrant

    knowledge = Knowledge(vector_db=Qdrant(collection="handbook", location=":memory:"))
    knowledge.insert(
        name="Staff handbook",
        text_content="You have 25 days of paid leave.\n\nExpenses over $500 require manager approval.",
        metadata={"department": "HR"},
        reader=TextReader(chunking_strategy=ParagraphChunking()),
    )
    for result in knowledge.search("Which expenses need approval?", max_results=1):
        print(
            result.meta_data["department"], "paragraph", result.meta_data["paragraph"]
        )
        print(result.content)
