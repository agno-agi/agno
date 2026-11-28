"""Tests for FixedSizeChunking with short documents and overlap."""

from agno.knowledge.chunking.fixed import FixedSizeChunking
from agno.knowledge.document.base import Document


def test_short_document_with_large_overlap_is_not_silently_dropped():
    """Test that a document shorter than the overlap is not dropped."""
    strategy = FixedSizeChunking(chunk_size=100, overlap=50)
    doc = Document(name="short", content="Hello world, this is short.")

    chunks = strategy.chunk(doc)

    assert len(chunks) == 1
    assert chunks[0].content == "Hello world, this is short."


def test_empty_document_still_returns_no_chunks():
    """Test that an empty document returns no chunks."""
    strategy = FixedSizeChunking(chunk_size=100, overlap=50)
    doc = Document(name="empty", content="")

    assert strategy.chunk(doc) == []


def test_long_document_still_chunks_with_overlap_and_no_duplication():
    """Test that a long document chunks with overlap and no duplicate tail."""
    strategy = FixedSizeChunking(chunk_size=20, overlap=5)
    doc = Document(name="long", content="a" * 100)

    chunks = strategy.chunk(doc)

    assert len(chunks) == 7
    assert [len(c.content) for c in chunks] == [20, 20, 20, 20, 20, 20, 10]


def test_repeated_whitespace_collapses_without_flattening_lines():
    """Test that cleaning keeps newlines and tabs while collapsing repeated whitespace."""
    strategy = FixedSizeChunking(chunk_size=100)
    doc = Document(name="structured", content="Steps:\n\n\n- Open a ticket\n\t- Attach   the receipt")

    chunks = strategy.chunk(doc)

    assert len(chunks) == 1
    assert chunks[0].content == "Steps:\n- Open a ticket\n\t- Attach the receipt"


def test_word_boundary_retreat_within_overlap_does_not_emit_char_shifted_duplicates():
    """Regression test for #12016: retreat within overlap must not advance by 1 char."""
    content = "intro paragraph about the project. " + ("x" * 5000) + " ending notes here."
    strategy = FixedSizeChunking(chunk_size=1000, overlap=200)
    doc = Document(name="long_unbroken", content=content)

    chunks = strategy.chunk(doc)

    assert chunks[0].content == "intro paragraph about the project."
    assert not chunks[1].content.startswith("ntro paragraph")
    assert len(chunks) < 10


def test_minimal_word_boundary_retreat_within_overlap():
    """Minimal repro for #12016: chunk_size=10, overlap=3 does not emit 'lo', 'o'."""
    strategy = FixedSizeChunking(chunk_size=10, overlap=3)
    doc = Document(name="minimal_retreat", content="hello " + ("x" * 50))

    chunks = strategy.chunk(doc)
    contents = [c.content for c in chunks]

    assert "lo" not in contents
    assert "o" not in contents
    assert "".join(contents[:1]) == "hello"
    assert any(c.startswith(" xxxxxxxxx") for c in contents)
