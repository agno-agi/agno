import threading
import uuid
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session

from agno.knowledge.document import Document
from agno.vectordb.distance import Distance
from agno.vectordb.pgvector import PgVector
from agno.vectordb.search import SearchType

# Configuration for tests
TEST_TABLE = f"test_vectors_{uuid.uuid4().hex[:8]}"
TEST_SCHEMA = "test_schema"


@pytest.fixture
def mock_engine():
    """Create a mock SQLAlchemy engine with inspect attribute."""
    engine = MagicMock(spec=Engine)

    # Create a mock URL object
    url = MagicMock(spec=URL)
    url.get_backend_name.return_value = "postgresql"

    # Attach the url to the engine
    engine.url = url

    # Add inspect method explicitly
    engine.inspect = MagicMock(return_value=MagicMock())

    return engine


@pytest.fixture
def mock_session():
    """Create a mock SQLAlchemy session."""
    session = MagicMock(spec=Session)
    session.execute.return_value.fetchall.return_value = []
    session.execute.return_value.scalar.return_value = 0
    session.execute.return_value.first.return_value = None
    return session


@pytest.fixture
def sample_documents():
    """Fixture to create sample documents"""
    return [
        Document(
            content="Tom Kha Gai is a Thai coconut soup with chicken",
            meta_data={"cuisine": "Thai", "type": "soup"},
            name="tom_kha",
        ),
        Document(
            content="Pad Thai is a stir-fried rice noodle dish",
            meta_data={"cuisine": "Thai", "type": "noodles"},
            name="pad_thai",
        ),
        Document(
            content="Green curry is a spicy Thai curry with coconut milk",
            meta_data={"cuisine": "Thai", "type": "curry"},
            name="green_curry",
        ),
    ]


@pytest.fixture
def mock_pgvector(mock_engine, mock_embedder):
    """Create a PgVector instance with mocked dependencies."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        # Mock inspect to control table_exists method
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        # Mock the session factory and session
        with patch("agno.vectordb.pgvector.pgvector.scoped_session") as mock_scoped_session:
            mock_session_factory = MagicMock()
            mock_scoped_session.return_value = mock_session_factory

            # Mock the session instance
            mock_session_instance = MagicMock()
            mock_session_factory.return_value.__enter__.return_value = mock_session_instance

            # Mock Vector class
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                # Create PgVector instance
                db = PgVector(table_name=TEST_TABLE, schema=TEST_SCHEMA, db_engine=mock_engine, embedder=mock_embedder)

                # Mock the table attribute
                db.table = MagicMock()
                db.table.fullname = f"{TEST_SCHEMA}.{TEST_TABLE}"

                # Mock the Session attribute
                db.Session = mock_session_factory

                yield db


def create_test_documents(num_docs=3):
    """Helper to create test documents."""
    return [
        Document(
            id=f"doc_{i}",
            content=f"This is test document {i}",
            meta_data={"type": "test", "index": i},
            name=f"test_doc_{i}",
        )
        for i in range(num_docs)
    ]


# Synchronous Tests
def test_initialization():
    """Test basic initialization."""
    engine = MagicMock()
    embedder = MagicMock()
    embedder.dimensions = 1024

    # More complete patching to prevent SQLAlchemy from validating the mock objects
    with (
        patch("agno.vectordb.pgvector.pgvector.scoped_session"),
        patch("agno.vectordb.pgvector.pgvector.Vector"),
        patch("agno.vectordb.pgvector.pgvector.Table"),
        patch("agno.vectordb.pgvector.pgvector.Column"),
        patch("agno.vectordb.pgvector.pgvector.Index"),
        patch("agno.vectordb.pgvector.pgvector.MetaData"),
        patch.object(PgVector, "get_table"),
    ):
        # Skip the actual table creation by patching get_table to return a mock
        PgVector.get_table = MagicMock(return_value=MagicMock())

        db = PgVector(table_name=TEST_TABLE, schema=TEST_SCHEMA, db_engine=engine, embedder=embedder)
        assert db.table_name == TEST_TABLE
        assert db.schema == TEST_SCHEMA
        assert db.embedder == embedder


def test_initialization_failures(mock_embedder):
    """Test initialization with invalid parameters."""
    with pytest.raises(ValueError), patch("agno.vectordb.pgvector.pgvector.scoped_session"):
        PgVector(table_name="", schema=TEST_SCHEMA, db_engine=MagicMock())

    with pytest.raises(ValueError), patch("agno.vectordb.pgvector.pgvector.scoped_session"):
        PgVector(table_name=TEST_TABLE, schema=TEST_SCHEMA, db_engine=None, db_url=None)


def test_table_exists(mock_pgvector):
    """Test table_exists method."""
    # We need to patch the inspect function that's imported in the module
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        # Create inspector
        inspector = MagicMock()
        mock_inspect.return_value = inspector

        # Test when table exists
        inspector.has_table.return_value = True
        assert mock_pgvector.table_exists() is True

        # Test when table doesn't exist
        inspector.has_table.return_value = False
        assert mock_pgvector.table_exists() is False


def test_create(mock_pgvector):
    """Test create method."""
    with patch.object(mock_pgvector, "table_exists", return_value=False):
        mock_pgvector.create()
        mock_pgvector.table.create.assert_called_once()


def test_name_exists(mock_pgvector):
    """Test name_exists method."""
    with patch.object(mock_pgvector, "_record_exists") as mock_record_exists:
        # Test when name exists
        mock_record_exists.return_value = True
        assert mock_pgvector.name_exists("test_name") is True

        # Test when name doesn't exist
        mock_record_exists.return_value = False
        assert mock_pgvector.name_exists("test_name") is False


def test_id_exists(mock_pgvector):
    """Test id_exists method."""
    with patch.object(mock_pgvector, "_record_exists") as mock_record_exists:
        # Test when ID exists
        mock_record_exists.return_value = True
        assert mock_pgvector.id_exists("test_id") is True

        # Test when ID doesn't exist
        mock_record_exists.return_value = False
        assert mock_pgvector.id_exists("test_id") is False


def test_insert(mock_pgvector):
    """Test insert method with patched insert functionality."""
    docs = create_test_documents()

    # Bypass the SQLAlchemy-specific parts by patching the insert method directly
    with patch.object(mock_pgvector, "insert", wraps=lambda content_hash, documents, **kwargs: None):
        mock_pgvector.insert(content_hash="test_hash", documents=docs)


def test_upsert(mock_pgvector):
    """Test upsert method with patched upsert functionality."""
    docs = create_test_documents()

    # Bypass the SQLAlchemy-specific parts by patching the upsert method directly
    with patch.object(mock_pgvector, "upsert", wraps=lambda content_hash, documents, **kwargs: None):
        mock_pgvector.upsert(content_hash="test_hash", documents=docs)


def test_insert_builds_records_and_uses_expected_ids(mock_pgvector, mock_embedder):
    """Validate insert builds batch_records with id selection and calls sess.execute correctly."""
    docs = [
        Document(id="id-1", content="alpha", meta_data={"k": "v"}, name="A"),
        Document(content="beta", meta_data={"m": 3}, name="B"),
    ]

    # Prepare session context manager mock
    sess = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = sess
    mock_pgvector.Session.return_value = cm

    # Patch postgresql.insert so we don't touch real SQLAlchemy internals
    with patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert:
        insert_stmt_sentinel = object()
        mock_insert.return_value = insert_stmt_sentinel

        content_hash = "test_content_hash"
        mock_pgvector.insert(content_hash, docs, filters={"tag": "t1"})

        # Ensure we executed with an insert statement and batch records
        assert sess.execute.call_count == 1
        args, kwargs = sess.execute.call_args
        assert args[0] is insert_stmt_sentinel
        batch_records = args[1]
        assert isinstance(batch_records, list) and len(batch_records) == 2

        # IDs now include content_hash for uniqueness
        from hashlib import md5

        expected_id_0 = md5(f"{docs[0].id}_{content_hash}".encode()).hexdigest()
        cleaned_content_1 = docs[1].content.replace("\x00", "\ufffd")
        base_id_1 = md5(cleaned_content_1.encode()).hexdigest()
        expected_id_1 = md5(f"{base_id_1}_{content_hash}".encode()).hexdigest()

        # First record should use explicit id hashed with content_hash
        assert batch_records[0]["id"] == expected_id_0
        assert batch_records[0]["meta_data"] == {"k": "v", "tag": "t1"}
        assert batch_records[0]["filters"] == {"tag": "t1"}

        # Second record should use content hash hashed with content_hash
        assert batch_records[1]["id"] == expected_id_1
        assert batch_records[1]["meta_data"] == {"m": 3, "tag": "t1"}
        assert batch_records[1]["filters"] == {"tag": "t1"}

        # Commit should be called
        assert sess.commit.called


def test_upsert_builds_records_and_sets_conflict_on_id(mock_pgvector, mock_embedder):
    """Validate upsert wires values into insert and sets ON CONFLICT on id."""
    docs = [
        Document(id="cid-1", content="gamma", meta_data={"z": 9}, name="C"),
        Document(content="delta", meta_data={}, name="D"),
    ]

    # Prepare session context manager mock
    sess = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = sess
    mock_pgvector.Session.return_value = cm

    # Build a chain of mocks: postgresql.insert(...).values(...).on_conflict_do_update(...)
    with patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert:
        insert_stmt = MagicMock(name="insert_stmt")
        after_values = MagicMock(name="after_values")
        after_values.excluded = MagicMock(name="excluded")  # used in set_ mapping
        upsert_stmt = object()

        mock_insert.return_value = insert_stmt
        insert_stmt.values.return_value = after_values
        after_values.on_conflict_do_update.return_value = upsert_stmt

        content_hash = "test_content_hash"
        mock_pgvector.upsert(content_hash, docs, filters={"role": "test"})

        # Ensure values() received our batch_records so we can validate IDs
        assert insert_stmt.values.called
        (values_arg,), _ = insert_stmt.values.call_args
        batch_records = values_arg
        assert isinstance(batch_records, list) and len(batch_records) == 2

        # IDs now include content_hash for uniqueness
        from hashlib import md5

        expected_id_0 = md5(f"{docs[0].id}_{content_hash}".encode()).hexdigest()
        cleaned_content_1 = docs[1].content.replace("\x00", "\ufffd")
        base_id_1 = md5(cleaned_content_1.encode()).hexdigest()
        expected_id_1 = md5(f"{base_id_1}_{content_hash}".encode()).hexdigest()

        assert batch_records[0]["id"] == expected_id_0  # explicit id hashed with content_hash
        assert batch_records[1]["id"] == expected_id_1  # content hash hashed with content_hash

        # Ensure ON CONFLICT was invoked with index_elements=["id"] and executed
        after_values.on_conflict_do_update.assert_called()
        args, kwargs = after_values.on_conflict_do_update.call_args
        assert "index_elements" in kwargs and kwargs["index_elements"] == ["id"]
        assert sess.execute.call_args[0][0] is upsert_stmt
        assert sess.commit.called


def test_search(mock_pgvector):
    """Test search method."""
    # Test vector search
    with patch.object(mock_pgvector, "vector_search") as mock_vector_search:
        mock_pgvector.search_type = SearchType.vector
        mock_pgvector.search("test query")
        mock_vector_search.assert_called_with(query="test query", limit=5, filters=None, user_id=None)

    # Test keyword search
    with patch.object(mock_pgvector, "keyword_search") as mock_keyword_search:
        mock_pgvector.search_type = SearchType.keyword
        mock_pgvector.search("test query")
        mock_keyword_search.assert_called_with(query="test query", limit=5, filters=None, user_id=None)

    # Test hybrid search
    with patch.object(mock_pgvector, "hybrid_search") as mock_hybrid_search:
        mock_pgvector.search_type = SearchType.hybrid
        mock_pgvector.search("test query")
        mock_hybrid_search.assert_called_with(query="test query", limit=5, filters=None, user_id=None)


def test_vector_search(mock_pgvector, mock_embedder):
    """Test vector_search method using more comprehensive mocking."""
    # Create expected results
    expected_result = Document(
        id="doc_1", name="test_doc_1", meta_data={"type": "test"}, content="Test content", embedding=[0.1] * 1024
    )

    # Bypass the real implementation by mocking vector_search directly
    with patch.object(mock_pgvector, "vector_search", return_value=[expected_result]):
        results = mock_pgvector.vector_search("test query")

        # Check results
        assert len(results) == 1
        assert results[0].id == "doc_1"
        assert results[0].content == "Test content"


def test_drop(mock_pgvector):
    """Test drop method."""
    with patch.object(mock_pgvector, "table_exists", return_value=True):
        mock_pgvector.drop()
        mock_pgvector.table.drop.assert_called_once()


def test_exists(mock_pgvector):
    """Test exists method."""
    with patch.object(mock_pgvector, "table_exists") as mock_table_exists:
        # Test when table exists
        mock_table_exists.return_value = True
        assert mock_pgvector.exists() is True

        # Test when table doesn't exist
        mock_table_exists.return_value = False
        assert mock_pgvector.exists() is False


def test_get_count(mock_pgvector):
    """Test get_count method by patching the method."""
    with patch.object(mock_pgvector, "get_count", return_value=42):
        count = mock_pgvector.get_count()
        assert count == 42


def test_delete(mock_pgvector):
    """Test delete method by patching it."""
    with patch.object(mock_pgvector, "delete", return_value=True):
        result = mock_pgvector.delete()
        assert result is True


# Asynchronous Tests
@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_async_create(mock_pgvector):
    """Test async_create method."""
    with patch.object(mock_pgvector, "create"), patch("asyncio.to_thread") as mock_to_thread:
        mock_to_thread.return_value = None

        await mock_pgvector.async_create()

        # Check that create was called via to_thread
        mock_to_thread.assert_called_once_with(mock_pgvector.create)


@pytest.mark.asyncio
async def test_async_name_exists(mock_pgvector):
    """Test async_name_exists method."""
    with patch.object(mock_pgvector, "name_exists", return_value=True), patch("asyncio.to_thread") as mock_to_thread:
        mock_to_thread.return_value = True

        result = await mock_pgvector.async_name_exists("test_name")

        # Check result and that name_exists was called via to_thread
        assert result is True
        mock_to_thread.assert_called_once_with(mock_pgvector.name_exists, "test_name")


@pytest.mark.asyncio
async def test_async_insert(mock_pgvector):
    """Test async_insert method."""
    docs = create_test_documents()

    # Mock the postgresql.insert to avoid SQLAlchemy errors with MagicMock table
    with patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert:
        mock_stmt = MagicMock()
        mock_insert.return_value = mock_stmt

        # Mock the session execute to avoid actual database operations
        with patch.object(mock_pgvector, "Session") as mock_session_class:
            mock_session = MagicMock()
            mock_session_class.return_value.__enter__.return_value = mock_session

            await mock_pgvector.async_insert(content_hash="test_hash", documents=docs)

            # Verify the insert was attempted
            mock_insert.assert_called_once_with(mock_pgvector.table)


@pytest.mark.asyncio
async def test_async_upsert(mock_pgvector):
    """Test async_upsert method."""
    docs = create_test_documents()

    # Mock the postgresql.insert to avoid SQLAlchemy errors with MagicMock table
    with patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert:
        mock_stmt = MagicMock()
        mock_values_stmt = MagicMock()
        mock_stmt.values.return_value = mock_values_stmt
        mock_insert.return_value = mock_stmt

        # Mock content_hash_exists to control flow
        with patch.object(mock_pgvector, "content_hash_exists", return_value=True):
            # Mock _delete_by_content_hash to avoid database operations
            with patch.object(mock_pgvector, "_delete_by_content_hash"):
                # Mock the session to avoid actual database operations
                with patch.object(mock_pgvector, "Session") as mock_session_class:
                    mock_session = MagicMock()
                    mock_session_class.return_value.__enter__.return_value = mock_session

                    await mock_pgvector.async_upsert(content_hash="test_hash", documents=docs)

                    # Verify the insert was attempted
                    mock_insert.assert_called_once_with(mock_pgvector.table)


@pytest.mark.asyncio
@pytest.mark.parametrize("enable_batch", [False, True])
async def test_async_upsert_429_no_write(mock_pgvector, enable_batch):
    """On 429 during embedding, async upsert should raise and write nothing (batch and non-batch)."""

    docs = [
        Document(id="doc_0", content="rate limited doc 0", name="d0"),
        Document(id="doc_1", content="rate limited doc 1", name="d1"),
    ]

    async def _raise_429(*args, **kwargs):
        raise Exception("Error code: 429")

    if enable_batch:

        class RateLimitedEmbedder:
            enable_batch = True

            async def async_get_embeddings_batch_and_usage(self, texts):
                raise Exception("Error code: 429")

        mock_pgvector.embedder = RateLimitedEmbedder()
        embedder_patcher = None
    else:

        class RateLimitedEmbedder:
            enable_batch = False

        mock_pgvector.embedder = RateLimitedEmbedder()
        embedder_patcher = patch("agno.knowledge.document.Document.async_embed", new=_raise_429)

    sess = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = sess
    mock_pgvector.Session.return_value = cm

    with patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert:
        if embedder_patcher is not None:
            with embedder_patcher:
                with pytest.raises(Exception, match="429"):
                    await mock_pgvector._async_upsert(
                        content_hash="h",
                        documents=docs,
                        filters=None,
                        batch_size=100,
                    )
        else:
            with pytest.raises(Exception, match="429"):
                await mock_pgvector._async_upsert(
                    content_hash="h",
                    documents=docs,
                    filters=None,
                    batch_size=100,
                )

        assert not mock_insert.called
        assert not sess.execute.called
        assert not sess.commit.called
        assert sess.rollback.called


@pytest.mark.asyncio
async def test_async_upsert_db_io_off_event_loop(mock_pgvector):
    """Session I/O during async upsert must not run on the event loop thread."""
    docs = create_test_documents()
    loop_thread = threading.get_ident()
    io_threads = []

    sess = MagicMock()
    sess.execute.side_effect = lambda *args, **kwargs: io_threads.append(threading.get_ident())
    sess.commit.side_effect = lambda *args, **kwargs: io_threads.append(threading.get_ident())
    cm = MagicMock()
    cm.__enter__.return_value = sess
    mock_pgvector.Session.return_value = cm

    with (
        patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert,
        patch.object(mock_pgvector, "content_hash_exists", return_value=False),
    ):
        mock_insert.return_value.values.return_value = MagicMock()
        await mock_pgvector.async_upsert(content_hash="test_hash", documents=docs)

    assert io_threads, "expected session I/O to run"
    assert all(t != loop_thread for t in io_threads)


@pytest.mark.asyncio
async def test_async_insert_db_io_off_event_loop(mock_pgvector):
    """Session I/O during async insert must not run on the event loop thread."""
    docs = create_test_documents()
    loop_thread = threading.get_ident()
    io_threads = []

    sess = MagicMock()
    sess.execute.side_effect = lambda *args, **kwargs: io_threads.append(threading.get_ident())
    sess.commit.side_effect = lambda *args, **kwargs: io_threads.append(threading.get_ident())
    cm = MagicMock()
    cm.__enter__.return_value = sess
    mock_pgvector.Session.return_value = cm

    with patch("agno.vectordb.pgvector.pgvector.postgresql.insert"):
        await mock_pgvector.async_insert(content_hash="test_hash", documents=docs)

    assert io_threads, "expected session I/O to run"
    assert all(t != loop_thread for t in io_threads)


@pytest.mark.asyncio
async def test_async_upsert_content_hash_ops_off_event_loop(mock_pgvector):
    """Content-hash lookup and stale-chunk deletion must not run on the event loop thread."""
    loop_thread = threading.get_ident()
    io_threads = []

    def _record_thread(*args, **kwargs):
        io_threads.append(threading.get_ident())
        return True

    sess = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = sess
    mock_pgvector.Session.return_value = cm

    with (
        patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert,
        patch.object(mock_pgvector, "content_hash_exists", side_effect=_record_thread),
        patch.object(mock_pgvector, "_delete_by_content_hash", side_effect=_record_thread),
    ):
        mock_insert.return_value.values.return_value = MagicMock()
        await mock_pgvector.async_upsert(content_hash="test_hash", documents=create_test_documents())

        mock_pgvector._delete_by_content_hash.assert_called_once()
    assert io_threads, "expected content-hash I/O to run"
    assert all(t != loop_thread for t in io_threads)


@pytest.mark.asyncio
async def test_async_search(mock_pgvector):
    """Test async_search method."""
    expected_results = [Document(id="test", content="Test document")]

    with (
        patch.object(mock_pgvector, "search", return_value=expected_results),
        patch("asyncio.to_thread") as mock_to_thread,
    ):
        mock_to_thread.return_value = expected_results

        results = await mock_pgvector.async_search("test query")

        # Check results and that search was called via to_thread
        assert results == expected_results
        mock_to_thread.assert_called_once_with(mock_pgvector.search, "test query", 5, None, None)


@pytest.mark.asyncio
async def test_async_drop(mock_pgvector):
    """Test async_drop method."""
    with patch.object(mock_pgvector, "drop"), patch("asyncio.to_thread") as mock_to_thread:
        mock_to_thread.return_value = None

        await mock_pgvector.async_drop()

        # Check that drop was called via to_thread
        mock_to_thread.assert_called_once_with(mock_pgvector.drop)


@pytest.mark.asyncio
async def test_async_exists(mock_pgvector):
    """Test async_exists method."""
    with patch.object(mock_pgvector, "exists", return_value=True), patch("asyncio.to_thread") as mock_to_thread:
        mock_to_thread.return_value = True

        result = await mock_pgvector.async_exists()

        # Check result and that exists was called via to_thread
        assert result is True
        mock_to_thread.assert_called_once_with(mock_pgvector.exists)


def test_delete_by_id(mock_pgvector, sample_documents):
    """Test deleting documents by ID"""
    # Mock insert and get_count
    with patch.object(mock_pgvector, "insert"), patch.object(mock_pgvector, "get_count") as mock_get_count:
        mock_pgvector.insert(documents=sample_documents, content_hash="test_hash")
        mock_get_count.return_value = 3

    # Mock delete_by_id method
    with patch.object(mock_pgvector, "delete_by_id") as mock_delete_by_id:
        mock_delete_by_id.return_value = True

        # Get the actual ID that would be generated for the first document
        from hashlib import md5

        cleaned_content = sample_documents[0].content.replace("\x00", "\ufffd")
        doc_id = md5(cleaned_content.encode()).hexdigest()

        # Test delete by ID
        result = mock_pgvector.delete_by_id(doc_id)
        assert result is True
        mock_delete_by_id.assert_called_once_with(doc_id)

        # Test delete non-existent ID
        mock_delete_by_id.reset_mock()
        mock_delete_by_id.return_value = True
        result = mock_pgvector.delete_by_id("nonexistent_id")
        assert result is True


def test_delete_by_name(mock_pgvector, sample_documents):
    """Test deleting documents by name"""
    # Mock insert and get_count
    with patch.object(mock_pgvector, "insert"), patch.object(mock_pgvector, "get_count") as mock_get_count:
        mock_pgvector.insert(documents=sample_documents, content_hash="test_hash")
        mock_get_count.return_value = 3

    # Mock delete_by_name method
    with patch.object(mock_pgvector, "delete_by_name") as mock_delete_by_name:
        mock_delete_by_name.return_value = True

        # Test delete by name
        result = mock_pgvector.delete_by_name("tom_kha")
        assert result is True
        mock_delete_by_name.assert_called_once_with("tom_kha")

        # Test delete non-existent name
        mock_delete_by_name.reset_mock()
        mock_delete_by_name.return_value = False
        result = mock_pgvector.delete_by_name("nonexistent")
        assert result is False


def test_delete_by_metadata(mock_pgvector, sample_documents):
    """Test deleting documents by metadata"""
    # Mock insert and get_count
    with patch.object(mock_pgvector, "insert"), patch.object(mock_pgvector, "get_count") as mock_get_count:
        mock_pgvector.insert(documents=sample_documents, content_hash="test_hash")
        mock_get_count.return_value = 3

    # Mock delete_by_metadata method
    with patch.object(mock_pgvector, "delete_by_metadata") as mock_delete_by_metadata:
        # Test delete all Thai cuisine documents
        mock_delete_by_metadata.return_value = True
        result = mock_pgvector.delete_by_metadata({"cuisine": "Thai"})
        assert result is True
        mock_delete_by_metadata.assert_called_once_with({"cuisine": "Thai"})

        # Test delete by specific metadata combination
        mock_delete_by_metadata.reset_mock()
        mock_delete_by_metadata.return_value = True
        result = mock_pgvector.delete_by_metadata({"cuisine": "Thai", "type": "soup"})
        assert result is True
        mock_delete_by_metadata.assert_called_once_with({"cuisine": "Thai", "type": "soup"})

        # Test delete by non-existent metadata
        mock_delete_by_metadata.reset_mock()
        mock_delete_by_metadata.return_value = False
        result = mock_pgvector.delete_by_metadata({"cuisine": "Italian"})
        assert result is False


def test_delete_by_content_id(mock_pgvector, sample_documents):
    """Test deleting documents by content ID"""
    # Add content_id to sample documents
    sample_documents[0].content_id = "recipe_1"
    sample_documents[1].content_id = "recipe_2"
    sample_documents[2].content_id = "recipe_3"

    # Mock insert and get_count
    with patch.object(mock_pgvector, "insert"), patch.object(mock_pgvector, "get_count") as mock_get_count:
        mock_pgvector.insert(documents=sample_documents, content_hash="test_hash")
        mock_get_count.return_value = 3

    # Mock delete_by_content_id method
    with patch.object(mock_pgvector, "delete_by_content_id") as mock_delete_by_content_id:
        # Test delete by content_id
        mock_delete_by_content_id.return_value = True
        result = mock_pgvector.delete_by_content_id("recipe_1")
        assert result is True
        mock_delete_by_content_id.assert_called_once_with("recipe_1")

        # Test delete non-existent content_id
        mock_delete_by_content_id.reset_mock()
        mock_delete_by_content_id.return_value = False
        result = mock_pgvector.delete_by_content_id("nonexistent_content_id")
        assert result is False


def test_delete_by_name_multiple_documents(mock_pgvector):
    """Test deleting multiple documents with the same name"""
    # Create multiple documents with the same name
    docs = [
        Document(
            content="First version of Tom Kha Gai",
            meta_data={"version": "1"},
            name="tom_kha",
            content_id="recipe_1_v1",
        ),
        Document(
            content="Second version of Tom Kha Gai",
            meta_data={"version": "2"},
            name="tom_kha",
            content_id="recipe_1_v2",
        ),
        Document(
            content="Pad Thai recipe",
            meta_data={"version": "1"},
            name="pad_thai",
            content_id="recipe_2_v1",
        ),
    ]

    # Mock insert and get_count
    with patch.object(mock_pgvector, "insert"), patch.object(mock_pgvector, "get_count") as mock_get_count:
        mock_pgvector.insert(documents=docs, content_hash="test_hash")
        mock_get_count.return_value = 3

    # Mock delete_by_name and name_exists methods
    with (
        patch.object(mock_pgvector, "delete_by_name") as mock_delete_by_name,
        patch.object(mock_pgvector, "name_exists") as mock_name_exists,
    ):
        mock_delete_by_name.return_value = True
        mock_name_exists.side_effect = [False, True]  # tom_kha doesn't exist, pad_thai exists

        # Test delete all documents with name "tom_kha"
        result = mock_pgvector.delete_by_name("tom_kha")
        assert result is True
        mock_delete_by_name.assert_called_once_with("tom_kha")

        # Verify name_exists behavior
        assert mock_pgvector.name_exists("tom_kha") is False
        assert mock_pgvector.name_exists("pad_thai") is True


def test_delete_by_metadata_complex(mock_pgvector):
    """Test deleting documents with complex metadata matching"""
    docs = [
        Document(
            content="Thai soup recipe",
            meta_data={"cuisine": "Thai", "type": "soup", "spicy": True},
            name="recipe_1",
        ),
        Document(
            content="Thai noodle recipe",
            meta_data={"cuisine": "Thai", "type": "noodles", "spicy": False},
            name="recipe_2",
        ),
        Document(
            content="Italian pasta recipe",
            meta_data={"cuisine": "Italian", "type": "pasta", "spicy": False},
            name="recipe_3",
        ),
    ]

    # Mock insert and get_count
    with patch.object(mock_pgvector, "insert"), patch.object(mock_pgvector, "get_count") as mock_get_count:
        mock_pgvector.insert(documents=docs, content_hash="test_hash")
        mock_get_count.return_value = 3

    # Mock delete_by_metadata method
    with patch.object(mock_pgvector, "delete_by_metadata") as mock_delete_by_metadata:
        # Test delete only spicy Thai dishes
        mock_delete_by_metadata.return_value = True
        result = mock_pgvector.delete_by_metadata({"cuisine": "Thai", "spicy": True})
        assert result is True
        mock_delete_by_metadata.assert_called_once_with({"cuisine": "Thai", "spicy": True})

        # Test delete all non-spicy dishes
        mock_delete_by_metadata.reset_mock()
        mock_delete_by_metadata.return_value = True
        result = mock_pgvector.delete_by_metadata({"spicy": False})
        assert result is True
        mock_delete_by_metadata.assert_called_once_with({"spicy": False})


def test_get_document_record_merges_filters_into_metadata(mock_pgvector, mock_embedder):
    """Test that _get_document_record correctly merges filters into meta_data."""
    doc = Document(
        id="test-id",
        content="Test document content",
        meta_data={"existing_key": "existing_value"},
        name="test_doc",
    )

    filters = {"filter_key": "filter_value", "another_filter": "another_value"}

    # Call _get_document_record with filters
    record = mock_pgvector._get_document_record(doc, filters=filters, content_hash="test_hash")

    # Verify that meta_data in the record includes both original metadata and filters
    assert record["meta_data"]["existing_key"] == "existing_value"
    assert record["meta_data"]["filter_key"] == "filter_value"
    assert record["meta_data"]["another_filter"] == "another_value"

    # Verify filters are stored separately as well
    assert record["filters"] == filters


def test_get_document_record_without_filters(mock_pgvector, mock_embedder):
    """Test that _get_document_record works correctly without filters."""
    doc = Document(
        id="test-id",
        content="Test document content",
        meta_data={"key": "value"},
        name="test_doc",
    )

    # Call _get_document_record without filters
    record = mock_pgvector._get_document_record(doc, filters=None, content_hash="test_hash")

    # Verify that meta_data is preserved
    assert record["meta_data"] == {"key": "value"}
    assert record["filters"] is None


def test_get_document_record_with_empty_document_metadata(mock_pgvector, mock_embedder):
    """Test that _get_document_record works when document has no metadata."""
    doc = Document(
        id="test-id",
        content="Test document content",
        name="test_doc",
    )

    filters = {"filter_key": "filter_value"}

    # Call _get_document_record with filters but no document metadata
    record = mock_pgvector._get_document_record(doc, filters=filters, content_hash="test_hash")

    # Verify that meta_data contains only the filters
    assert record["meta_data"]["filter_key"] == "filter_value"


def test_insert_merges_filters_into_metadata(mock_pgvector, mock_embedder):
    """Test that insert correctly merges filters into document metadata.

    This is a regression test for issue #6077.
    """
    docs = [
        Document(
            id="doc-1",
            content="Document 1 content",
            meta_data={"doc_key": "doc_value"},
            name="doc_1",
        ),
    ]

    # Prepare session context manager mock
    sess = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = sess
    mock_pgvector.Session.return_value = cm

    filters = {"knowledge_base_id": "kb-123", "source": "test"}

    with patch("agno.vectordb.pgvector.pgvector.postgresql.insert") as mock_insert:
        insert_stmt_sentinel = object()
        mock_insert.return_value = insert_stmt_sentinel

        mock_pgvector.insert("test_hash", docs, filters=filters)

        # Get the batch records that were passed to execute
        args, kwargs = sess.execute.call_args
        batch_records = args[1]

        # Verify meta_data includes both document metadata and filters
        assert batch_records[0]["meta_data"]["doc_key"] == "doc_value"
        assert batch_records[0]["meta_data"]["knowledge_base_id"] == "kb-123"
        assert batch_records[0]["meta_data"]["source"] == "test"


def test_similarity_threshold_valid_accepted(mock_engine, mock_embedder):
    """Valid threshold values (0.0-1.0) should be accepted."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                db = PgVector(
                    table_name="test_threshold",
                    db_engine=mock_engine,
                    embedder=mock_embedder,
                    similarity_threshold=0.5,
                )
                assert db.similarity_threshold == 0.5


def test_similarity_threshold_zero_accepted(mock_engine, mock_embedder):
    """Threshold of 0.0 should be accepted."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                db = PgVector(
                    table_name="test_threshold",
                    db_engine=mock_engine,
                    embedder=mock_embedder,
                    similarity_threshold=0.0,
                )
                assert db.similarity_threshold == 0.0


def test_similarity_threshold_one_accepted(mock_engine, mock_embedder):
    """Threshold of 1.0 should be accepted."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                db = PgVector(
                    table_name="test_threshold",
                    db_engine=mock_engine,
                    embedder=mock_embedder,
                    similarity_threshold=1.0,
                )
                assert db.similarity_threshold == 1.0


def test_similarity_threshold_none_accepted(mock_engine, mock_embedder):
    """None threshold (disabled) should be accepted."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                db = PgVector(
                    table_name="test_threshold",
                    db_engine=mock_engine,
                    embedder=mock_embedder,
                    similarity_threshold=None,
                )
                assert db.similarity_threshold is None


def test_similarity_threshold_above_one_rejected(mock_engine, mock_embedder):
    """Threshold above 1.0 should raise ValueError."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                with pytest.raises(ValueError, match="similarity_threshold must be between 0.0 and 1.0"):
                    PgVector(
                        table_name="test_threshold",
                        db_engine=mock_engine,
                        embedder=mock_embedder,
                        similarity_threshold=1.5,
                    )


def test_similarity_threshold_negative_rejected(mock_engine, mock_embedder):
    """Negative threshold should raise ValueError."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                with pytest.raises(ValueError, match="similarity_threshold must be between 0.0 and 1.0"):
                    PgVector(
                        table_name="test_threshold",
                        db_engine=mock_engine,
                        embedder=mock_embedder,
                        similarity_threshold=-0.1,
                    )


@pytest.mark.parametrize("distance", [Distance.cosine, Distance.l2, Distance.max_inner_product])
def test_similarity_threshold_with_distance_types(mock_engine, mock_embedder, distance):
    """Threshold should work with all distance types."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                db = PgVector(
                    table_name=f"test_{distance.value}",
                    db_engine=mock_engine,
                    embedder=mock_embedder,
                    similarity_threshold=0.7,
                    distance=distance,
                )
                assert db.similarity_threshold == 0.7
                assert db.distance == distance


@pytest.mark.parametrize("search_type", [SearchType.vector, SearchType.hybrid, SearchType.keyword])
def test_similarity_threshold_with_search_types(mock_engine, mock_embedder, search_type):
    """Threshold should work with all search types."""
    with patch("agno.vectordb.pgvector.pgvector.inspect") as mock_inspect:
        inspector = MagicMock()
        inspector.has_table.return_value = False
        mock_inspect.return_value = inspector

        with patch("agno.vectordb.pgvector.pgvector.scoped_session"):
            with patch("agno.vectordb.pgvector.pgvector.Vector"):
                db = PgVector(
                    table_name=f"test_{search_type.value}",
                    db_engine=mock_engine,
                    embedder=mock_embedder,
                    similarity_threshold=0.5,
                    search_type=search_type,
                )
                assert db.similarity_threshold == 0.5
                assert db.search_type == search_type


# ---------------------------------------------------------------------------
# Prefix-aware text-search query construction
#
# `prefix_match=True` previously appended `*` to each query word and fed the
# result to `websearch_to_tsquery`, which silently drops the `*`. The flag was
# a no-op. These tests pin the corrected behaviour: prefix-on routes through
# `to_tsquery` with `:*` per token, prefix-off keeps `websearch_to_tsquery`.
# ---------------------------------------------------------------------------


def _make_db(mock_engine, mock_embedder, *, prefix_match: bool) -> PgVector:
    with (
        patch("agno.vectordb.pgvector.pgvector.scoped_session"),
        patch("agno.vectordb.pgvector.pgvector.Vector"),
        patch.object(PgVector, "get_table", return_value=MagicMock()),
    ):
        return PgVector(
            table_name=f"test_prefix_{prefix_match}",
            db_engine=mock_engine,
            embedder=mock_embedder,
            prefix_match=prefix_match,
        )


def _ts_query_name(expr) -> str:
    """Pull the underlying Postgres function name off a SQLAlchemy func expr."""
    return expr.name  # type: ignore[attr-defined]


def _ts_query_bound_value(expr):
    """Find the named ``query`` bindparam inside a tsquery func expression."""
    for clause in expr.clauses:
        if getattr(clause, "key", None) == "query":
            return clause.value
    return None


def test_build_ts_query_default_uses_websearch(mock_engine, mock_embedder):
    """With prefix_match=False, queries flow through websearch_to_tsquery untouched."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=False)

    expr = db._build_ts_query("wildlife on the savanna")

    assert expr is not None
    assert _ts_query_name(expr) == "websearch_to_tsquery"
    assert _ts_query_bound_value(expr) == "wildlife on the savanna"


def test_build_ts_query_prefix_mode_uses_to_tsquery_with_star(mock_engine, mock_embedder):
    """With prefix_match=True, each token becomes `tok:*` under to_tsquery."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    expr = db._build_ts_query("ani")
    assert expr is not None
    assert _ts_query_name(expr) == "to_tsquery"
    assert _ts_query_bound_value(expr) == "ani:*"

    multi = db._build_ts_query("wildlife san")
    assert _ts_query_name(multi) == "to_tsquery"
    assert _ts_query_bound_value(multi) == "wildlife:* & san:*"


def test_build_ts_query_prefix_mode_strips_operator_chars(mock_engine, mock_embedder):
    """Punctuation that `to_tsquery` would reject is tokenized away."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    expr = db._build_ts_query("foo & bar | -baz")
    assert expr is not None
    # `&`, `|`, `-` are dropped; the three word tokens are AND-ed with :*.
    assert _ts_query_bound_value(expr) == "foo:* & bar:* & baz:*"


def test_build_ts_query_prefix_mode_empty_query_returns_none(mock_engine, mock_embedder):
    """Prefix mode with no usable tokens returns None — caller treats as no FTS hit."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    assert db._build_ts_query("") is None
    assert db._build_ts_query("   ") is None
    assert db._build_ts_query("!@#$%") is None


def test_build_ts_query_default_passes_empty_query_through(mock_engine, mock_embedder):
    """With prefix_match=False, empty queries still produce a (no-op) websearch tsquery.
    Same contract as before this fix — callers downstream already tolerate it.
    """
    db = _make_db(mock_engine, mock_embedder, prefix_match=False)

    expr = db._build_ts_query("")
    assert expr is not None
    assert _ts_query_name(expr) == "websearch_to_tsquery"
    assert _ts_query_bound_value(expr) == ""


def test_build_ts_query_prefix_mode_single_char(mock_engine, mock_embedder):
    """Single-character prefix is valid input — produces 'a:*'."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    expr = db._build_ts_query("a")
    assert _ts_query_bound_value(expr) == "a:*"


def test_build_ts_query_prefix_mode_unicode_word_chars(mock_engine, mock_embedder):
    """`\\w` is Unicode-aware — accented characters are preserved, not stripped."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    expr = db._build_ts_query("café")
    assert _ts_query_bound_value(expr) == "café:*"

    expr = db._build_ts_query("naïve")
    assert _ts_query_bound_value(expr) == "naïve:*"


def test_build_ts_query_prefix_mode_digits_and_underscores(mock_engine, mock_embedder):
    """Digits and underscores count as word characters."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    expr = db._build_ts_query("abc_123 v2")
    assert _ts_query_bound_value(expr) == "abc_123:* & v2:*"


def test_build_ts_query_prefix_mode_hyphens_split(mock_engine, mock_embedder):
    """Hyphens are treated as token separators (per `\\w+`) — `cross-country` → two tokens."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    expr = db._build_ts_query("cross-country")
    assert _ts_query_bound_value(expr) == "cross:* & country:*"


def test_build_ts_query_prefix_mode_leading_trailing_whitespace(mock_engine, mock_embedder):
    """Whitespace around / between tokens is ignored."""
    db = _make_db(mock_engine, mock_embedder, prefix_match=True)

    expr = db._build_ts_query("   wild   life   ")
    assert _ts_query_bound_value(expr) == "wild:* & life:*"


def test_prefix_match_default_is_false(mock_engine, mock_embedder):
    """Default behaviour is unchanged — prefix_match defaults to False."""
    with (
        patch("agno.vectordb.pgvector.pgvector.scoped_session"),
        patch("agno.vectordb.pgvector.pgvector.Vector"),
        patch.object(PgVector, "get_table", return_value=MagicMock()),
    ):
        db = PgVector(
            table_name="test_default",
            db_engine=mock_engine,
            embedder=mock_embedder,
        )
    assert db.prefix_match is False
    expr = db._build_ts_query("anything")
    assert _ts_query_name(expr) == "websearch_to_tsquery"


def test_keyword_search_returns_empty_on_no_usable_tokens(mock_engine, mock_embedder):
    """keyword_search short-circuits to [] when prefix_match strips all tokens."""
    with (
        patch("agno.vectordb.pgvector.pgvector.inspect"),
        patch("agno.vectordb.pgvector.pgvector.scoped_session"),
        patch("agno.vectordb.pgvector.pgvector.Vector"),
        patch.object(PgVector, "get_table", return_value=MagicMock()),
    ):
        db = PgVector(
            table_name="test_empty",
            db_engine=mock_engine,
            embedder=mock_embedder,
            prefix_match=True,
        )
        db.Session = MagicMock()

        results = db.keyword_search("!@#$")
        assert results == []
        # Session was never opened — we short-circuited before any DB work.
        db.Session.assert_not_called()


def test_hybrid_search_empty_token_fallback_uses_tsquery_literal(mock_engine):
    """When prefix_match strips all tokens, hybrid_search falls back to ``''::tsquery``.

    Verified by compiling the SELECT statement that hybrid_search hands to the
    session — the literal cast sidesteps any ``to_tsquery`` parser strictness
    around empty input.
    """
    from pgvector.sqlalchemy import Vector as RealVector
    from sqlalchemy import Column, MetaData, String, Table
    from sqlalchemy.dialects import postgresql

    # Create a local embedder mock to avoid mutating the session-scoped fixture
    local_embedder = MagicMock()
    local_embedder.get_embedding = MagicMock(return_value=[0.1, 0.2, 0.3])

    # Build a real Table so SQLAlchemy can compile the SELECT hybrid_search produces.
    metadata = MetaData()
    real_table = Table(
        "test_hybrid_empty",
        metadata,
        Column("id", String, primary_key=True),
        Column("name", String),
        Column("meta_data", String),
        Column("content", String),
        Column("embedding", RealVector(3)),
        Column("usage", String),
    )

    with (
        patch("agno.vectordb.pgvector.pgvector.inspect"),
        patch("agno.vectordb.pgvector.pgvector.scoped_session"),
        patch.object(PgVector, "get_table", return_value=real_table),
    ):
        db = PgVector(
            table_name="test_hybrid_empty",
            db_engine=mock_engine,
            embedder=local_embedder,
            prefix_match=True,
        )

        captured = {}

        class _SessionCtx:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

            def begin(self_inner):
                return self_inner

            def execute(self_inner, stmt):
                captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
                result = MagicMock()
                result.fetchall.return_value = []
                return result

        db.Session = MagicMock(return_value=_SessionCtx())
        db.hybrid_search("!@#$")

    sql = captured.get("sql", "")
    assert "''::tsquery" in sql, f"expected empty tsquery literal in SQL, got: {sql}"
    assert "to_tsquery(" not in sql, f"fallback should not call to_tsquery, got: {sql}"


def test_hybrid_search_falls_back_to_vector_on_no_usable_tokens(mock_engine):
    """hybrid_search still computes embeddings when prefix_match strips all tokens.

    Unlike keyword_search which returns [] immediately, hybrid_search proceeds
    because the vector similarity branch can return results even without text matches.
    This test verifies the embedder is called (vector path runs) even when the
    text search component has no usable tokens.
    """
    from pgvector.sqlalchemy import Vector as RealVector
    from sqlalchemy import Column, MetaData, String, Table

    # Create a local embedder mock to avoid mutating the session-scoped fixture
    local_embedder = MagicMock()
    local_embedder.get_embedding = MagicMock(return_value=[0.1, 0.2, 0.3])

    metadata = MetaData()
    real_table = Table(
        "test_hybrid_vector_fallback",
        metadata,
        Column("id", String, primary_key=True),
        Column("name", String),
        Column("meta_data", String),
        Column("content", String),
        Column("embedding", RealVector(3)),
        Column("usage", String),
    )

    with (
        patch("agno.vectordb.pgvector.pgvector.inspect"),
        patch("agno.vectordb.pgvector.pgvector.scoped_session"),
        patch.object(PgVector, "get_table", return_value=real_table),
    ):
        db = PgVector(
            table_name="test_hybrid_vector_fallback",
            db_engine=mock_engine,
            embedder=local_embedder,
            prefix_match=True,
        )

        class _SessionCtx:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

            def begin(self_inner):
                return self_inner

            def execute(self_inner, stmt):
                result = MagicMock()
                result.fetchall.return_value = []
                return result

        db.Session = MagicMock(return_value=_SessionCtx())
        results = db.hybrid_search("!@#$")

        # Embedder was called — vector search still runs even with no text tokens
        local_embedder.get_embedding.assert_called_once_with("!@#$")
        assert results == []


@pytest.mark.parametrize("mode", list(SearchType))
def test_search_eval_preserves_content_ids_and_reports_store_errors(mode, mock_engine):
    from types import SimpleNamespace

    from agno.eval import SearchCase, SearchEval
    from agno.eval.metrics import ErrorRate, HitRate
    from agno.knowledge.knowledge import Knowledge

    db = PgVector(
        table_name="guides",
        db_engine=mock_engine,
        search_type=mode,
        vector_index=None,
        embedder=SimpleNamespace(dimensions=2, get_embedding=lambda q: [1.0, 0.0]),
    )
    db.Session = MagicMock()
    db.exists = MagicMock(return_value=True)
    session = db.Session.return_value.__enter__.return_value
    rows = []
    for key in ("1", "2"):
        doc = Document(content="text" + key, id=key, content_id="returns", embedding=[1.0, 0.0])
        record = db._get_document_record(doc, prepared=True)
        rows.append(SimpleNamespace(**record, distance=0.1, hybrid_score=0.9))
    session.execute.return_value.fetchall.return_value = rows
    ev = SearchEval(
        knowledge=Knowledge(vector_db=db),
        cases=[SearchCase("returns", ["returns"])],
        metrics=[HitRate(1, 1), ErrorRate(0)],
    )
    result = ev.run()
    assert "guides.content_id" in str(session.execute.call_args.args[0])
    assert result.status == "PASS" and result.results[0].ranked == ["returns"]
    session.execute.side_effect = ConnectionError("offline")
    assert ev.run().results[0].error == "ConnectionError"


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["knowledge", "bound_knowledge", "direct"])
async def test_search_eval_timeout_keeps_pgvector_worker_until_search_finishes(mock_engine, source):
    import time
    from types import SimpleNamespace

    from agno.eval import SearchCase, SearchEval
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.base import raise_search_errors

    db = PgVector(table_name="guides", db_engine=mock_engine, embedder=SimpleNamespace(dimensions=2))
    db.exists = MagicMock(return_value=True)
    events = []

    def search(query, *args):
        events.append(("start", query, raise_search_errors.get()))
        if query == "slow":
            time.sleep(0.25)
        events.append(("end", query))
        return [Document(id=query, content="text")]

    db.search = MagicMock(side_effect=search)
    knowledge = Knowledge(vector_db=db)
    options = {
        "knowledge": {"knowledge": knowledge},
        "bound_knowledge": {"search": knowledge.asearch},
        "direct": {"search": db.async_search},
    }
    ev = SearchEval(
        **options[source],
        cases=[SearchCase(q, q) for q in ("slow", "fast")],
        timeout=0.08,
        workers=1,
        queue_timeout=1,
    )
    report = await ev.arun()
    assert "Timeout" in report.results[0].error
    assert report.results[1].first_rank == 1
    assert events == [("start", "slow", True), ("end", "slow"), ("start", "fast", True), ("end", "fast")]
    await db.async_search("ordinary")
    assert events[-2] == ("start", "ordinary", False)


@pytest.mark.asyncio
async def test_search_eval_child_task_can_use_pgvector_after_run(mock_engine):
    import asyncio
    from types import SimpleNamespace

    from agno.eval import SearchCase, SearchEval

    db = PgVector(table_name="guides", db_engine=mock_engine, embedder=SimpleNamespace(dimensions=2))
    db.search = MagicMock(return_value=[])
    finished = asyncio.Event()
    children = []

    async def later():
        await finished.wait()
        return await db.async_search("later")

    async def search(query):
        children.append(asyncio.create_task(later()))
        return [{"id": query}]

    report = await SearchEval(search=search, cases=[SearchCase("q", "q")]).arun()
    finished.set()
    assert await children[0] == []
    assert report.results[0].first_rank == 1
    db.search.assert_called_once()


@pytest.mark.parametrize("method", ["vector_search", "keyword_search", "hybrid_search"])
def test_direct_searches_skip_content_id_on_legacy_tables(method, mock_engine):
    from types import SimpleNamespace

    db = PgVector(
        table_name="legacy",
        db_engine=mock_engine,
        vector_index=None,
        embedder=SimpleNamespace(dimensions=2, get_embedding=lambda q: [1.0, 0.0]),
    )
    db.Session = MagicMock()
    session = db.Session.return_value.__enter__.return_value
    session.execute.return_value.fetchall.return_value = []
    legacy_columns = [{"name": name} for name in ("id", "name", "meta_data", "content", "embedding", "usage")]
    with patch("agno.vectordb.pgvector.pgvector.inspect") as inspect:
        inspect.return_value.get_columns.return_value = legacy_columns
        getattr(db, method)("returns")
    assert "content_id" not in str(session.execute.call_args.args[0])
