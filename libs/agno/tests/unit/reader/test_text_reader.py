import asyncio
from contextlib import ExitStack
from io import BytesIO, StringIO
from pathlib import Path
from typing import List
from unittest.mock import patch

import pytest

from agno.knowledge.document.base import Document
from agno.knowledge.reader.text_reader import TextReader


@pytest.fixture
def test_read_text_file_path(tmp_path):
    # Create a temporary text file
    text_path = tmp_path / "test.txt"
    test_data = "Hello, world!"
    text_path.write_text(test_data)

    reader = TextReader()
    documents = reader.read(text_path)

    assert len(documents) == 1
    assert documents[0].name == "test"
    assert documents[0].content == test_data


def test_read_text_bytesio():
    # Create a BytesIO object with text data
    test_data = "Hello, world!"
    text_bytes = BytesIO(test_data.encode())
    text_bytes.name = "test.txt"

    reader = TextReader()
    documents = reader.read(text_bytes)

    assert len(documents) == 1
    assert documents[0].name == "test"
    assert documents[0].content == test_data


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("chunk", [False, True], ids=["whole", "chunked"])
@pytest.mark.parametrize("stream_type", ["stringio", "text_file", "utf8_bytes", "latin1_bytes"])
async def test_read_text_and_binary_streams(tmp_path, use_async, chunk, stream_type):
    content = "Agent notes: café." if stream_type == "latin1_bytes" else "Agent notes: café 中文."
    encoding = None if stream_type == "utf8_bytes" else "latin-1"

    with ExitStack() as stack:
        if stream_type == "text_file":
            path = tmp_path / "notes.txt"
            path.write_text(content, encoding="utf-8")
            stream = stack.enter_context(path.open(encoding="utf-8"))
        elif stream_type == "stringio":
            stream = stack.enter_context(StringIO(content))
        else:
            stream = stack.enter_context(BytesIO(content.encode(encoding or "utf-8")))

        # Reading must rewind the input; text streams are already decoded.
        stream.read(3)
        reader = TextReader(chunk=chunk, encoding=encoding)
        documents = await reader.async_read(stream, name="notes") if use_async else reader.read(stream, name="notes")

        assert len(documents) == 1
        assert documents[0].content == content
        assert documents[0].name == "notes"
        assert not stream.closed


def test_chunking():
    # Test document chunking functionality
    test_data = "Hello, world!"
    text_bytes = BytesIO(test_data.encode())
    text_bytes.name = "test.txt"

    reader = TextReader()
    reader.chunk = True
    # Mock the chunk_document method
    reader.chunk_document = lambda doc: [
        Document(name=f"{doc.name}_chunk_{i}", id=f"{doc.id}_chunk_{i}", content=f"chunk_{i}", meta_data={"chunk": i})
        for i in range(2)
    ]

    documents = reader.read(text_bytes)

    assert len(documents) == 2
    assert all(doc.name.startswith("test_chunk_") for doc in documents)
    assert all(doc.id.endswith("_chunk_0") or doc.id.endswith("_chunk_1") for doc in documents)
    assert all("chunk" in doc.meta_data for doc in documents)


def test_file_not_found():
    reader = TextReader()
    documents = reader.read(Path("nonexistent.txt"))
    assert len(documents) == 0


def test_unsupported_file_type():
    reader = TextReader()
    documents = reader.read("not_a_path_or_bytesio")
    assert len(documents) == 0


def test_empty_text_file(tmp_path):
    # Test handling of empty text file
    text_path = tmp_path / "empty.txt"
    text_path.write_text("")

    reader = TextReader()
    documents = reader.read(text_path)

    # No chunks can be extracted from an empty file
    assert len(documents) == 0


def test_unicode_content(tmp_path):
    # Test handling of Unicode content
    test_data = "Hello, 世界!"
    text_path = tmp_path / "unicode.txt"
    text_path.write_text(test_data)

    reader = TextReader()
    documents = reader.read(text_path)

    assert len(documents) == 1
    assert documents[0].content == test_data


def test_large_text_file(tmp_path):
    # Test handling of large text files
    test_data = "Hello, world!\n" * 1000
    text_path = tmp_path / "large.txt"
    text_path.write_text(test_data)

    reader = TextReader()
    documents = reader.read(text_path)

    # 3 chunks should be created
    assert len(documents) == 3
    assert documents[0].name == "large"


def test_invalid_encoding(tmp_path):
    # Test handling of invalid encoding
    text_path = tmp_path / "invalid.txt"
    try:
        with open(text_path, "wb") as f:
            f.write(b"\xff\xfe\x00\x00")  # Invalid UTF-8

        reader = TextReader()
        documents = reader.read(text_path)
        assert len(documents) == 0
    finally:
        # Clean up the file
        if text_path.exists():
            text_path.unlink()


def test_cp950_encoding(tmp_path):
    # Test handling of CP-950 (Traditional Chinese) encoded file
    test_data = "中文測試"  # Chinese test text
    text_path = tmp_path / "cp950.txt"
    try:
        with open(text_path, "w", encoding="cp950") as f:
            f.write(test_data)

        reader = TextReader()
        documents = reader.read(text_path)

        # Currently returns 0 as TextReader only supports UTF-8
        assert len(documents) == 0
    finally:
        # Clean up the file
        if text_path.exists():
            text_path.unlink()


@pytest.mark.asyncio
async def test_async_read_text_file_path(tmp_path):
    # Create a temporary text file
    text_path = tmp_path / "test.txt"
    test_data = "Hello, world!"
    text_path.write_text(test_data)

    reader = TextReader()
    documents = await reader.async_read(text_path)

    assert len(documents) == 1
    assert documents[0].name == "test"
    assert documents[0].content == test_data


@pytest.mark.asyncio
async def test_async_read_text_bytesio():
    test_data = "Hello, world!"
    text_bytes = BytesIO(test_data.encode())
    text_bytes.name = "test.txt"

    reader = TextReader()
    documents = await reader.async_read(text_bytes)

    assert len(documents) == 1
    assert documents[0].name == "test"
    assert documents[0].content == test_data


@pytest.mark.asyncio
async def test_async_chunking():
    test_data = "Hello, world!"
    text_bytes = BytesIO(test_data.encode())
    text_bytes.name = "test.txt"

    reader = TextReader()
    reader.chunk = True
    reader.chunk_document = lambda doc: [
        Document(name=f"{doc.name}_chunk_{i}", id=f"{doc.id}_chunk_{i}", content=f"chunk_{i}", meta_data={"chunk": i})
        for i in range(2)
    ]

    documents = await reader.async_read(text_bytes)

    assert len(documents) == 2
    assert all(doc.name.startswith("test_chunk_") for doc in documents)
    assert all(
        doc.id.endswith("_chunk_0") or doc.id.endswith("_chunk_1")
        # Check if the id ends with "_chunk_0" or "_chunk_1"
        for doc in documents
    )
    assert all("chunk" in doc.meta_data for doc in documents)


@pytest.mark.asyncio
async def test_async_file_not_found():
    reader = TextReader()
    documents = await reader.async_read(Path("nonexistent.txt"))
    assert len(documents) == 0


@pytest.mark.asyncio
async def test_async_unsupported_file_type():
    reader = TextReader()
    documents = await reader.async_read("not_a_path_or_bytesio")
    assert len(documents) == 0


@pytest.mark.asyncio
async def test_async_empty_text_file(tmp_path):
    """Empty file produces no chunks (consistent with sync behavior)."""
    text_path = tmp_path / "empty.txt"
    text_path.write_text("")

    reader = TextReader()
    documents = await reader.async_read(text_path)

    # No chunks can be extracted from an empty file (matches sync behavior)
    assert len(documents) == 0


@pytest.mark.asyncio
async def test_async_unicode_content(tmp_path):
    test_data = "Hello, 世界!"
    text_path = tmp_path / "unicode.txt"
    text_path.write_text(test_data)

    reader = TextReader()
    documents = await reader.async_read(text_path)

    assert len(documents) == 1
    assert documents[0].content == test_data


@pytest.mark.asyncio
async def test_async_large_text_file(tmp_path):
    test_data = "Hello, world!\n" * 1000
    text_path = tmp_path / "large.txt"
    text_path.write_text(test_data)

    reader = TextReader()
    reader.chunk = True
    documents = await reader.async_read(text_path)

    assert len(documents) > 0
    assert all(doc.name == "large" for doc in documents)


@pytest.mark.asyncio
async def test_async_with_aiofiles(tmp_path):
    test_data = "Hello, world!"
    text_path = tmp_path / "test.txt"
    text_path.write_text(test_data)

    with patch("aiofiles.open") as mock_aiofiles:
        # Mock the async context manager
        mock_aiofiles.return_value.__aenter__.return_value.read.return_value = test_data

        reader = TextReader()
        documents = await reader.async_read(text_path)

        assert len(documents) == 1
        assert documents[0].content == test_data
        mock_aiofiles.assert_called_once()


@pytest.mark.asyncio
async def test_async_without_aiofiles(tmp_path):
    test_data = "Hello, world!"
    text_path = tmp_path / "test.txt"
    text_path.write_text(test_data)

    with patch("agno.knowledge.reader.text_reader.aiofiles", create=True) as mock_aiofiles:
        mock_aiofiles.open.side_effect = ImportError

        reader = TextReader()
        documents = await reader.async_read(text_path)

        assert len(documents) == 1
        assert documents[0].content == test_data


@pytest.mark.asyncio
async def test_async_invalid_encoding(tmp_path):
    text_path = tmp_path / "invalid.txt"
    try:
        with open(text_path, "wb") as f:
            f.write(b"\xff\xfe\x00\x00")  # Invalid UTF-8

        reader = TextReader()
        documents = await reader.async_read(text_path)
        assert len(documents) == 0
    finally:
        if text_path.exists():
            text_path.unlink()


@pytest.mark.asyncio
async def test_async_parallel_chunking():
    test_data = "Hello, world!"
    text_bytes = BytesIO(test_data.encode())
    text_bytes.name = "test.txt"

    reader = TextReader()
    reader.chunk = True

    # Mock chunking to return multiple documents
    reader.chunk_document = lambda doc: [
        Document(name=f"{doc.name}_chunk_{i}", id=f"{doc.id}_chunk_{i}", content=f"chunk_{i}", meta_data={"chunk": i})
        for i in range(2)
    ]

    # Create a mock async chunk processor
    async def mock_async_chunk_processor(document: Document) -> List[Document]:
        await asyncio.sleep(0.1)  # Simulate async work
        return reader.chunk_document(document)

    # Save original and replace with mock
    original_processor = reader._async_chunk_document
    reader._async_chunk_document = mock_async_chunk_processor

    try:
        documents = await reader.async_read(text_bytes)
        assert len(documents) == 2  # Should return 2 chunks
        assert all(doc.name.startswith("test_chunk_") for doc in documents)
        assert all(doc.id.endswith("_chunk_0") or doc.id.endswith("_chunk_1") for doc in documents)
        assert all("chunk" in doc.meta_data for doc in documents)
    finally:
        # Restore original processor
        reader._async_chunk_document = original_processor


def test_text_reader_chunk_size_propagation():
    """Test that chunk_size is propagated to default chunking strategy"""
    from agno.knowledge.chunking.fixed import FixedSizeChunking
    from agno.knowledge.reader.text_reader import TextReader

    reader = TextReader(chunk_size=400)
    assert reader.chunk_size == 400
    assert reader.chunking_strategy.chunk_size == 400
    assert isinstance(reader.chunking_strategy, FixedSizeChunking)


def test_text_reader_default_chunk_size():
    """Test default chunk_size is 5000"""
    from agno.knowledge.chunking.fixed import FixedSizeChunking
    from agno.knowledge.reader.text_reader import TextReader

    reader = TextReader()
    assert reader.chunk_size == 5000
    assert reader.chunking_strategy.chunk_size == 5000
    assert isinstance(reader.chunking_strategy, FixedSizeChunking)


def test_text_reader_stream_preserves_multi_dot_name():
    """Regression test for #12151: stream names must preserve dots before the extension."""
    import io

    from agno.knowledge.reader.text_reader import TextReader

    stream = io.BytesIO(b"hello\n")
    stream.name = "prices.us.txt"
    documents = TextReader(chunk=False).read(stream)
    assert len(documents) == 1
    assert documents[0].name == "prices.us"

    dotfile_stream = io.BytesIO(b"KEY=val\n")
    dotfile_stream.name = ".env"
    dotfile_docs = TextReader(chunk=False).read(dotfile_stream)
    assert len(dotfile_docs) == 1
    assert dotfile_docs[0].name == ".env"
