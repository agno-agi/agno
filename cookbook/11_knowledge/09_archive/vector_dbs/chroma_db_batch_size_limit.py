"""
Insert a large document in ChromaDB
===================================

Agno batches inserts to respect the limits of the installed ChromaDB version.
This example uses an in-memory database and sends roughly 6,000 text chunks to
the default OpenAI embedder. Set OPENAI_API_KEY and expect embedding charges.
"""

from agno.knowledge.chunking.fixed import FixedSizeChunking
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reader.text_reader import TextReader
from agno.vectordb.chroma import ChromaDb

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CHUNK_SIZE = 1000  # Small chunk size to generate many chunks
TARGET_CHUNKS = 6000  # Exceeds the batch limit on some versions
TEXT_SIZE = CHUNK_SIZE * TARGET_CHUNKS

# ---------------------------------------------------------------------------
# Generate Large Text Document
# ---------------------------------------------------------------------------

paragraph_template = """
Section {section}: Technical Overview of System Component {component}

This section provides detailed information about component {component} of the system.
The component is responsible for handling various operations and maintaining state.
Key features include data processing, error handling, and integration with other
system components. Performance characteristics depend on configuration parameters
and operational environment. Refer to the configuration guide for optimal settings.

Implementation Details:
- Module initialization occurs during system startup
- Resource allocation follows best practices for memory management
- Error recovery mechanisms ensure system stability
- Logging provides detailed diagnostics for troubleshooting

Configuration Parameters:
- timeout: Maximum wait time for operations (default: 30 seconds)
- buffer_size: Internal buffer allocation (default: 1024 bytes)
- retry_count: Number of retry attempts on failure (default: 3)
- enable_logging: Toggle diagnostic output (default: true)

For more information, consult the API documentation and implementation guide.
"""

if __name__ == "__main__":
    paragraph_size = len(paragraph_template.format(section=1, component=1))
    num_paragraphs = TEXT_SIZE // paragraph_size + 1
    large_text = "".join(
        paragraph_template.format(section=i, component=i)
        for i in range(1, num_paragraphs + 1)
    )

    vector_db = ChromaDb(collection="large_doc_test", persistent_client=False)
    knowledge = Knowledge(name="Large Document Test", vector_db=vector_db)
    reader = TextReader(
        chunking_strategy=FixedSizeChunking(chunk_size=CHUNK_SIZE, overlap=0)
    )

    print(f"Inserting {len(large_text):,} characters into ChromaDB.")
    knowledge.insert(
        name="Large Technical Manual", text_content=large_text, reader=reader
    )
    print(f"Stored {vector_db.get_count():,} chunks.")
