import asyncio
import json
from hashlib import md5
from typing import Any, Dict, List, Optional, Union

try:
    from sqlalchemy.dialects import mysql
    from sqlalchemy.engine import Engine, create_engine
    from sqlalchemy.exc import NoSuchTableError
    from sqlalchemy.inspection import inspect
    from sqlalchemy.orm import Session, sessionmaker
    from sqlalchemy.schema import Column, MetaData, Table
    from sqlalchemy.sql.expression import func, select, text, update
    from sqlalchemy.types import DateTime
except ImportError:
    raise ImportError("`sqlalchemy` not installed")

from agno.filters import FilterExpr
from agno.knowledge.document import Document
from agno.knowledge.embedder import Embedder
from agno.knowledge.reranker.base import Reranker
from agno.utils.log import log_debug, log_error, log_info, log_warning
from agno.vectordb.base import (
    VectorDb,
    aembed_before_replace,
    embed_before_replace,
    exact_owner_search,
    is_rate_limit_error,
    raise_embedding_failures,
    raise_search_errors,
)
from agno.vectordb.distance import Distance


class SingleStore(VectorDb):
    def __init__(
        self,
        collection: str,
        schema: Optional[str] = "ai",
        db_url: Optional[str] = None,
        db_engine: Optional[Engine] = None,
        embedder: Optional[Embedder] = None,
        distance: Distance = Distance.cosine,
        reranker: Optional[Reranker] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        # index: Optional[Union[Ivfflat, HNSW]] = HNSW(),
    ):
        _engine: Optional[Engine] = db_engine
        if _engine is None and db_url is not None:
            _engine = create_engine(db_url)

        if _engine is None:
            raise ValueError("Must provide either db_url or db_engine")

        self.collection: str = collection
        self.schema: Optional[str] = schema
        self.db_url: Optional[str] = db_url
        # Initialize base class with name and description
        super().__init__(name=name, description=description)

        self.db_engine: Engine = _engine
        self.metadata: MetaData = MetaData(schema=self.schema)
        if embedder is None:
            from agno.knowledge.embedder.openai import OpenAIEmbedder

            embedder = OpenAIEmbedder()
            log_debug("Embedder not provided, using OpenAIEmbedder as default.")
        self.embedder: Embedder = embedder
        self.dimensions: Optional[int] = self.embedder.dimensions

        self.distance: Distance = distance
        # self.index: Optional[Union[Ivfflat, HNSW]] = index
        self.Session: sessionmaker[Session] = sessionmaker(bind=self.db_engine)
        self.reranker: Optional[Reranker] = reranker
        # Whether the live table has the ``user_id`` column. Resolved lazily and cached.
        self._owner_column_exists: Optional[bool] = None
        self.table: Table = self.get_table()

    def get_table(self) -> Table:
        """
        Define the table structure.

        Returns:
            Table: SQLAlchemy Table object.
        """
        return Table(
            self.collection,
            self.metadata,
            Column("id", mysql.TEXT),
            Column("name", mysql.TEXT),
            Column("meta_data", mysql.TEXT),
            Column("content", mysql.TEXT),
            Column("embedding", mysql.TEXT),  # Placeholder for the vector column
            Column("usage", mysql.TEXT),
            Column("created_at", DateTime(timezone=True), server_default=text("now()")),
            Column("updated_at", DateTime(timezone=True), onupdate=text("now()")),
            Column("content_hash", mysql.TEXT),
            Column("content_id", mysql.TEXT),
            # Owner for per-user isolation; NULL means shared / unscoped.
            Column("user_id", mysql.VARCHAR(255), nullable=True),
            extend_existing=True,
        )

    def create(self) -> None:
        """
        Create the table if it does not exist.
        """
        if not self.table_exists():
            log_info(f"Creating table: {self.collection}")
            with self.db_engine.connect() as connection:
                connection.execute(
                    text(f"""
                    CREATE TABLE IF NOT EXISTS {self.schema}.{self.collection} (
                        id TEXT,
                        name TEXT,
                        meta_data TEXT,
                        content TEXT,
                        embedding VECTOR({self.dimensions}) NOT NULL,
                        `usage` TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                        content_hash TEXT,
                        content_id TEXT,
                        user_id VARCHAR(255)
                    );
                    """)
                )
            self._owner_column_exists = True
            # Call optimize to create indexes
            self.optimize()

    def table_exists(self) -> bool:
        """
        Check if the table exists.

        Returns:
            bool: True if the table exists, False otherwise.
        """
        log_debug(f"Checking if table exists: {self.table.name}")
        try:
            return inspect(self.db_engine).has_table(self.table.name, schema=self.schema)
        except Exception as e:
            log_error(f"Unexpected error: {str(e)}")
            return False

    def _user_id_column_exists(self) -> bool:
        """
        Check if the live table has the ``user_id`` column. Tables created before v3 lack it.

        Returns:
            bool: True if the column exists, False otherwise.
        """
        if self._owner_column_exists is None:
            try:
                columns = inspect(self.db_engine).get_columns(self.collection, schema=self.schema)
                self._owner_column_exists = any(col["name"] == "user_id" for col in columns)
            except NoSuchTableError:
                # No live table yet — it will be created with the column.
                self._owner_column_exists = True
            except Exception:
                # Assume migrated for this call only; uncached, so the next call re-inspects.
                log_warning(
                    f"Could not inspect table '{self.collection}' for the user_id column; "
                    "proceeding as migrated for this operation."
                )
                return True
        return self._owner_column_exists

    def _require_owner_column(self, user_id: Optional[str]) -> bool:
        """
        Gate a ``user_id``-column reference on the live schema.

        Returns True when the column exists, False when it is missing and the operation is
        unscoped. A scoped operation on an unmigrated table raises instead.
        """
        if self._user_id_column_exists():
            return True
        if user_id is None:
            return False
        # The cached answer may predate a migration run — re-inspect once before refusing.
        self._owner_column_exists = None
        if self._user_id_column_exists():
            return True
        raise ValueError(
            f"user_id={user_id!r} was passed but table '{self.table.fullname}' predates per-user "
            "isolation and has no 'user_id' column. Run the v2 -> v3 migration "
            "(libs/agno/migrations/v2_to_v3/migrate_sql_vectordbs.py) or recreate the table."
        )

    def _apply_user_scope(self, stmt, user_id: Optional[str]):
        """Scope stmt to this owner's rows plus shared (``user_id IS NULL``) rows. None adds no predicate."""
        if exact_owner_search.get() and self._require_owner_column(user_id):
            return stmt.where(self.table.c.user_id == user_id)
        if user_id is None:
            return stmt
        return stmt.where((self.table.c.user_id == user_id) | (self.table.c.user_id.is_(None)))

    def _scoped_record_id(self, base_id: str, content_hash: str, user_id: Optional[str]) -> str:
        """
        Fold the owner into the deterministic record id so two users upserting the same content
        get distinct row ids; None keeps the base id. ``base_id`` is digested with
        ``content_hash`` first so ('doc_1', 'alice') and ('doc', '1_alice') cannot collide.
        """
        record_id = md5(f"{base_id}_{content_hash}".encode()).hexdigest()
        if user_id is None:
            return record_id
        return md5(f"{record_id}_{user_id}".encode()).hexdigest()

    def content_hash_exists(self, content_hash: str, user_id: Optional[str] = None) -> bool:
        """
        Validating if the document exists or not

        Args:
            content_hash (str): Content hash to look for in the scoped bucket
            user_id (Optional[str]): Scope the check to this owner's rows. None scopes to the
                shared bucket (user_id IS NULL) alone, matching what _delete_by_content_hash clears.
        """
        # On a pre-v3 table every row is unowned, so the shared bucket is the whole table.
        scope_to_owner = self._require_owner_column(user_id)
        with self.Session.begin() as sess:
            stmt = select(self.table.c.name).where(self.table.c.content_hash == content_hash)
            if scope_to_owner:
                if user_id is not None:
                    stmt = stmt.where(self.table.c.user_id == user_id)
                else:
                    stmt = stmt.where(self.table.c.user_id.is_(None))
            result = sess.execute(stmt).first()
            return result is not None

    def name_exists(self, name: str) -> bool:
        """
        Validate if a row with this name exists or not

        Args:
            name (str): Name to check
        """
        with self.Session.begin() as sess:
            stmt = select(self.table.c.name).where(self.table.c.name == name)
            result = sess.execute(stmt).first()
            return result is not None

    def id_exists(self, id: str) -> bool:
        """
        Validate if a row with this id exists or not

        Args:
            id (str): Id to check
        """
        with self.Session.begin() as sess:
            stmt = select(self.table.c.id).where(self.table.c.id == id)
            result = sess.execute(stmt).first()
            return result is not None

    @staticmethod
    def _validate_batch_size(batch_size: int) -> None:
        """Reject a non-positive batch_size before any embedding or writes happen."""
        if batch_size <= 0:
            raise ValueError(f"batch_size must be a positive integer, got {batch_size}")

    @staticmethod
    def _batch_documents(documents: List[Document], batch_size: int) -> List[List[Document]]:
        """Split documents into consecutive batches of at most ``batch_size``."""
        return [documents[start : start + batch_size] for start in range(0, len(documents), batch_size)]

    def insert(
        self,
        content_hash: str,
        documents: List[Document],
        filters: Optional[Dict[str, Any]] = None,
        batch_size: int = 10,
        user_id: Optional[str] = None,
    ) -> None:
        """
        Insert documents into the table.

        Args:
            documents (List[Document]): List of documents to insert.
            filters (Optional[Dict[str, Any]]): Optional filters for the insert.
            batch_size (int): Number of documents to insert in each batch.
            user_id (Optional[str]): Owner for per-user isolation; None means shared.
        """
        self._validate_batch_size(batch_size)
        self._require_owner_column(user_id)
        for batch in self._batch_documents(documents, batch_size):
            # One transaction per batch, so a failure only rolls back its own batch.
            with self.Session.begin() as sess:
                counter = 0
                for document in batch:
                    document.embed(embedder=self.embedder)
                    cleaned_content = document.content.replace("\x00", "\ufffd")
                    # Include content_hash in ID to ensure uniqueness across different content hashes
                    base_id = document.id or md5(cleaned_content.encode()).hexdigest()
                    record_id = self._scoped_record_id(base_id, content_hash, user_id)
                    _id = record_id

                    meta_data_json = json.dumps(document.meta_data)
                    usage_json = json.dumps(document.usage)

                    # Convert embedding list to SingleStore VECTOR format
                    embeddings = f"[{','.join(map(str, document.embedding))}]" if document.embedding else None

                    record: Dict[str, Any] = dict(
                        id=_id,
                        name=document.name,
                        meta_data=meta_data_json,
                        content=cleaned_content,
                        embedding=embeddings,
                        usage=usage_json,
                        content_hash=content_hash,
                        content_id=document.content_id,
                    )
                    # Only name the owner column when the live table has it.
                    if self._user_id_column_exists():
                        record["user_id"] = user_id

                    stmt = mysql.insert(self.table).values(**record)
                    sess.execute(stmt)
                    counter += 1
                    log_debug(f"Inserted document: {document.name} ({document.meta_data})")

                sess.commit()
                log_debug(f"Committed batch of {counter} documents")

    def upsert_available(self) -> bool:
        """Indicate that upsert functionality is available."""
        return True

    def upsert(
        self,
        content_hash: str,
        documents: List[Document],
        filters: Optional[Dict[str, Any]] = None,
        batch_size: int = 20,
        user_id: Optional[str] = None,
    ) -> None:
        # Validate before the delete below so a bad batch_size cannot drop existing chunks.
        self._validate_batch_size(batch_size)
        # Embed before the delete below: clearing the old chunks first would destroy
        # retrievable content if the embedder then fails.
        embed_before_replace(documents, self.embedder)
        self._require_owner_column(user_id)
        if self.content_hash_exists(content_hash, user_id=user_id):
            self._delete_by_content_hash(content_hash, user_id=user_id)
        self._upsert(
            content_hash=content_hash, documents=documents, filters=filters, batch_size=batch_size, user_id=user_id
        )

    def _upsert(
        self,
        content_hash: str,
        documents: List[Document],
        filters: Optional[Dict[str, Any]] = None,
        batch_size: int = 20,
        user_id: Optional[str] = None,
    ) -> None:
        """
        Upsert (insert or update) documents in the table.

        Args:
            documents (List[Document]): List of documents to upsert.
            filters (Optional[Dict[str, Any]]): Optional filters for the upsert.
            batch_size (int): Number of documents to upsert in each batch.
            user_id (Optional[str]): Owner for per-user isolation; None means shared.
        """
        self._validate_batch_size(batch_size)
        for batch in self._batch_documents(documents, batch_size):
            # One transaction per batch, so a failure only rolls back its own batch.
            with self.Session.begin() as sess:
                counter = 0
                for document in batch:
                    document.embed(embedder=self.embedder)
                    cleaned_content = document.content.replace("\x00", "\ufffd")
                    # Include content_hash in ID to ensure uniqueness across different content hashes
                    base_id = document.id or md5(cleaned_content.encode()).hexdigest()
                    record_id = self._scoped_record_id(base_id, content_hash, user_id)
                    _id = record_id

                    meta_data_json = json.dumps(document.meta_data)
                    usage_json = json.dumps(document.usage)

                    # Convert embedding list to SingleStore VECTOR format
                    embeddings = f"[{','.join(map(str, document.embedding))}]" if document.embedding else None

                    record: Dict[str, Any] = dict(
                        id=_id,
                        name=document.name,
                        meta_data=meta_data_json,
                        content=cleaned_content,
                        embedding=embeddings,
                        usage=usage_json,
                        content_hash=content_hash,
                        content_id=document.content_id,
                    )
                    set_clause: Dict[str, Any] = dict(
                        name=document.name,
                        meta_data=meta_data_json,
                        content=cleaned_content,
                        embedding=embeddings,
                        usage=usage_json,
                        content_hash=content_hash,
                        content_id=document.content_id,
                    )
                    # Only name the owner column when the live table has it.
                    if self._user_id_column_exists():
                        record["user_id"] = user_id
                        set_clause["user_id"] = user_id

                    stmt = mysql.insert(self.table).values(**record).on_duplicate_key_update(**set_clause)
                    sess.execute(stmt)
                    counter += 1
                    log_debug(f"Upserted document: {document.name} ({document.meta_data})")

                sess.commit()
                log_debug(f"Committed batch of {counter} documents")

    def search(
        self,
        query: str,
        limit: int = 5,
        filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
        user_id: Optional[str] = None,
    ) -> List[Document]:
        """
        Search for documents based on a query and optional filters.

        Args:
            query (str): The search query.
            limit (int): The maximum number of results to return.
            filters (Optional[Dict[str, Any]]): Optional filters for the search.
            user_id (Optional[str]): Scope to this owner's rows plus shared
                (user_id IS NULL) rows. None is unscoped.

        Returns:
            List[Document]: List of documents that match the query.
        """
        self._require_owner_column(user_id)
        if filters is not None:
            log_warning("Filters are not supported in SingleStore. No filters will be applied.")
        query_embedding = self.embedder.get_embedding(query)
        if query_embedding is None:
            if raise_search_errors.get():
                raise RuntimeError("Missing query embedding")
            log_error(f"Error getting embedding for Query: {query}")
            return []

        columns = [
            self.table.c.name,
            self.table.c.meta_data,
            self.table.c.content,
            self.table.c.embedding,
            self.table.c.usage,
            self.table.c.content_id,
        ]

        stmt = select(*columns)

        # if filters is not None:
        #     for key, value in filters.items():
        #         if hasattr(self.table.c, key):
        #             stmt = stmt.where(getattr(self.table.c, key) == value)

        stmt = self._apply_user_scope(stmt, user_id)

        if self.distance == Distance.l2:
            stmt = stmt.order_by(self.table.c.embedding.max_inner_product(query_embedding))
        if self.distance == Distance.cosine:
            embeddings = json.dumps(query_embedding)
            dot_product_expr = func.dot_product(self.table.c.embedding, text(":embedding"))
            stmt = stmt.order_by(dot_product_expr.desc())
            stmt = stmt.params(embedding=embeddings)
            # stmt = stmt.order_by(self.table.c.embedding.cosine_distance(query_embedding))
        if self.distance == Distance.max_inner_product:
            stmt = stmt.order_by(self.table.c.embedding.max_inner_product(query_embedding))

        stmt = stmt.limit(limit=limit)
        log_debug(f"Query: {stmt}")

        # Get neighbors
        # This will only work if embedding column is created with `vector` data type.
        with self.Session.begin() as sess:
            sess.execute(text("SET vector_type_project_format = JSON"))
            neighbors = sess.execute(stmt).fetchall() or []
            #         if self.index is not None:
            #             if isinstance(self.index, Ivfflat):
            #                 # Assuming 'nprobe' is a relevant parameter to be set for the session
            #                 # Update the session settings based on the Ivfflat index configuration
            #                 sess.execute(text(f"SET SESSION nprobe = {self.index.nprobe}"))
            #             elif isinstance(self.index, HNSWFlat):
            #                 # Assuming 'ef_search' is a relevant parameter to be set for the session
            #                 # Update the session settings based on the HNSW index configuration
            #                 sess.execute(text(f"SET SESSION ef_search = {self.index.ef_search}"))

        # Build search results
        search_results: List[Document] = []
        for neighbor in neighbors:
            meta_data_dict = json.loads(neighbor.meta_data) if neighbor.meta_data else {}
            usage_dict = json.loads(neighbor.usage) if neighbor.usage else {}

            # Convert SingleStore VECTOR type to list
            embedding_list = []
            if neighbor.embedding:
                try:
                    embedding_list = json.loads(neighbor.embedding)
                except Exception as e:
                    log_error(f"Error extracting vector: {str(e)}")
                    embedding_list = []

            search_results.append(
                Document(
                    name=neighbor.name,
                    meta_data=meta_data_dict,
                    content=neighbor.content,
                    content_id=neighbor.content_id,
                    embedder=self.embedder,
                    embedding=embedding_list,
                    usage=usage_dict,
                )
            )

        if self.reranker:
            search_results = self.reranker.rerank(query=query, documents=search_results)

        return search_results

    def drop(self) -> None:
        """
        Delete the table.
        """
        if self.table_exists():
            log_debug(f"Deleting table: {self.collection}")
            self.table.drop(self.db_engine)
            # The next table under this name is created with the owner column.
            self._owner_column_exists = None

    def exists(self) -> bool:
        """
        Check if the table exists.

        Returns:
            bool: True if the table exists, False otherwise.
        """
        return self.table_exists()

    def get_count(self) -> int:
        """
        Get the count of rows in the table.

        Returns:
            int: The count of rows.
        """
        with self.Session.begin() as sess:
            stmt = select(func.count(self.table.c.name)).select_from(self.table)
            result = sess.execute(stmt).scalar()
            if result is not None:
                return int(result)
            return 0

    def _index_exists(self, index_name: str) -> bool:
        """
        Check if an index with the given name exists on the table.

        Args:
            index_name (str): The name of the index to check.

        Returns:
            bool: True if the index exists, False otherwise.
        """
        try:
            with self.db_engine.connect() as connection:
                stmt = text(
                    "SELECT 1 FROM information_schema.STATISTICS "
                    "WHERE TABLE_SCHEMA = :schema AND TABLE_NAME = :table AND INDEX_NAME = :index LIMIT 1"
                ).bindparams(schema=self.schema, table=self.collection, index=index_name)
                return connection.execute(stmt).first() is not None
        except Exception as e:
            log_error(f"Error checking if index '{index_name}' exists: {str(e)}")
            return False

    def optimize(self) -> None:
        """
        Create the ``user_id`` index that scoped queries need.
        """
        index_name = f"idx_{self.collection}_user_id"
        if self._index_exists(index_name):
            log_debug(f"Index already exists: {index_name}")
            return

        # USING HASH: the scope predicate is equality on both halves, and a columnstore
        # table (the default type) rejects USING BTREE.
        try:
            with self.db_engine.connect() as connection:
                connection.execute(
                    text(f"ALTER TABLE {self.schema}.{self.collection} ADD INDEX {index_name} (user_id) USING HASH")
                )
            log_info(f"Created index: {index_name}")
        except Exception as e:
            # Not fatal: the scoped queries still run, just unindexed.
            log_warning(f"Could not create index {index_name}: {str(e)}")

    def delete(self) -> bool:
        """
        Clear all rows from the table.

        Returns:
            bool: True if the table was cleared, False otherwise.
        """
        from sqlalchemy import delete

        with self.Session.begin() as sess:
            stmt = delete(self.table)
            sess.execute(stmt)
            return True

    def delete_by_id(self, id: str) -> bool:
        """
        Delete a document by its ID.
        """
        from sqlalchemy import delete

        try:
            with self.Session.begin() as sess:
                stmt = delete(self.table).where(self.table.c.id == id)
                result = sess.execute(stmt)  # type: ignore
                log_info(f"Deleted {result.rowcount} records with ID {id} from table '{self.table.name}'.")  # type: ignore
                return result.rowcount > 0  # type: ignore
        except Exception as e:
            log_error(f"Error deleting document with ID {id}: {str(e)}")
            return False

    def delete_by_content_id(self, content_id: str, user_id: Optional[str] = None) -> bool:
        """
        Delete a document by its content ID, scoped to user_id when set.
        """
        from sqlalchemy import delete

        # Outside the try so a scoped delete raises instead of returning False.
        self._require_owner_column(user_id)
        try:
            with self.Session.begin() as sess:
                stmt = delete(self.table).where(self.table.c.content_id == content_id)
                if user_id is not None:
                    stmt = stmt.where(self.table.c.user_id == user_id)
                result = sess.execute(stmt)  # type: ignore
                log_info(
                    f"Deleted {result.rowcount} records with content_id {content_id} from table '{self.table.name}'."  # type: ignore
                )
                return result.rowcount > 0  # type: ignore
        except Exception as e:
            log_error(f"Error deleting document with content_id {content_id}: {str(e)}")
            return False

    def delete_by_name(self, name: str) -> bool:
        """
        Delete a document by its name.
        """
        from sqlalchemy import delete

        try:
            with self.Session.begin() as sess:
                stmt = delete(self.table).where(self.table.c.name == name)
                result = sess.execute(stmt)  # type: ignore
                log_info(f"Deleted {result.rowcount} records with name '{name}' from table '{self.table.name}'.")  # type: ignore
                return result.rowcount > 0  # type: ignore
        except Exception as e:
            log_error(f"Error deleting document with name {name}: {str(e)}")
            return False

    def delete_by_metadata(self, metadata: Dict[str, Any]) -> bool:
        """
        Delete documents by metadata.
        """
        if not metadata:
            return False

        from sqlalchemy import delete, select

        try:
            with self.Session.begin() as sess:

                def _json_values_equal(left: Any, right: Any) -> bool:
                    if isinstance(left, bool) != isinstance(right, bool):
                        return False
                    if isinstance(left, dict) and isinstance(right, dict):
                        return left.keys() == right.keys() and all(_json_values_equal(left[k], right[k]) for k in left)
                    if isinstance(left, list) and isinstance(right, list):
                        return len(left) == len(right) and all(_json_values_equal(a, b) for a, b in zip(left, right))
                    return left == right

                rows = sess.execute(select(self.table.c.id, self.table.c.meta_data).execution_options(yield_per=1000))
                matching_ids: List[Any] = []
                for row in rows:
                    raw_meta = row.meta_data
                    if isinstance(raw_meta, str):
                        try:
                            row_meta = json.loads(raw_meta)
                        except (ValueError, TypeError):
                            continue
                    elif isinstance(raw_meta, dict):
                        row_meta = raw_meta
                    else:
                        continue
                    if not isinstance(row_meta, dict):
                        continue
                    if all(k in row_meta and _json_values_equal(row_meta[k], v) for k, v in metadata.items()):
                        matching_ids.append(row.id)

                if not matching_ids:
                    log_info(f"Deleted 0 records with metadata {metadata} from table '{self.table.name}'.")
                    return False

                total_deleted = 0
                chunk_size = 500
                for start in range(0, len(matching_ids), chunk_size):
                    chunk = matching_ids[start : start + chunk_size]
                    stmt = delete(self.table).where(self.table.c.id.in_(chunk))
                    result = sess.execute(stmt)  # type: ignore
                    total_deleted += result.rowcount or 0  # type: ignore
                log_info(f"Deleted {total_deleted} records with metadata {metadata} from table '{self.table.name}'.")
                return total_deleted > 0
        except Exception as e:
            log_error(f"Error deleting documents with metadata {metadata}: {str(e)}")
            return False

    async def async_create(self) -> None:
        raise NotImplementedError(f"Async not supported on {self.__class__.__name__}.")

    async def async_insert(
        self,
        content_hash: str,
        documents: List[Document],
        filters: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
    ) -> None:
        self._require_owner_column(user_id)
        if self.embedder.enable_batch and hasattr(self.embedder, "async_get_embeddings_batch_and_usage"):
            # Use batch embedding when enabled and supported
            try:
                # Extract content from all documents
                doc_contents = [doc.content for doc in documents]

                # Get batch embeddings and usage
                embeddings, usages = await self.embedder.async_get_embeddings_batch_and_usage(doc_contents)

                # Process documents with pre-computed embeddings
                for j, doc in enumerate(documents):
                    try:
                        if j < len(embeddings):
                            doc.embedding = embeddings[j]
                            doc.usage = usages[j] if j < len(usages) else None
                    except Exception as e:
                        log_error(f"Error assigning batch embedding to document '{doc.name}': {str(e)}")

            except Exception as e:
                # A throttle must not fall back to per-item calls, which would throttle harder.
                is_rate_limit = is_rate_limit_error(e)

                if is_rate_limit:
                    log_error(f"Rate limit detected during batch embedding.: {str(e)}")
                    raise e
                else:
                    log_error(f"Async batch embedding failed, falling back to individual embeddings: {str(e)}")
                    # Fall back to individual embedding
                    embed_tasks = [doc.async_embed(embedder=self.embedder) for doc in documents]
                    results = await asyncio.gather(*embed_tasks, return_exceptions=True)
                    raise_embedding_failures(results)
        else:
            # Use individual embedding
            embed_tasks = [document.async_embed(embedder=self.embedder) for document in documents]
            results = await asyncio.gather(*embed_tasks, return_exceptions=True)
            raise_embedding_failures(results)

        with self.Session.begin() as sess:
            counter = 0
            for document in documents:
                cleaned_content = document.content.replace("\x00", "\ufffd")
                # Include content_hash in ID to ensure uniqueness across different content hashes
                base_id = document.id or md5(cleaned_content.encode()).hexdigest()
                record_id = self._scoped_record_id(base_id, content_hash, user_id)
                _id = record_id

                meta_data_json = json.dumps(document.meta_data)
                usage_json = json.dumps(document.usage)

                # Convert embedding list to SingleStore VECTOR format
                embeddings = f"[{','.join(map(str, document.embedding))}]" if document.embedding else None

                record: Dict[str, Any] = dict(
                    id=_id,
                    name=document.name,
                    meta_data=meta_data_json,
                    content=cleaned_content,
                    embedding=embeddings,
                    usage=usage_json,
                    content_hash=content_hash,
                    content_id=document.content_id,
                )
                # Only name the owner column when the live table has it.
                if self._user_id_column_exists():
                    record["user_id"] = user_id

                stmt = mysql.insert(self.table).values(**record)
                sess.execute(stmt)
                counter += 1
                log_debug(f"Inserted document: {document.name} ({document.meta_data})")

            sess.commit()
            log_debug(f"Committed {counter} documents")

    async def async_upsert(
        self,
        content_hash: str,
        documents: List[Document],
        filters: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
    ) -> None:
        """
        Upsert (insert or update) documents in the table.

        Args:
            documents (List[Document]): List of documents to upsert.
            filters (Optional[Dict[str, Any]]): Optional filters for the upsert.
            user_id (Optional[str]): Owner for per-user isolation; None means shared.
        """
        # Embed before the delete below: clearing the old chunks first would destroy
        # retrievable content if the embedder then fails.
        await aembed_before_replace(documents, self.embedder)
        self._require_owner_column(user_id)
        # The table has no unique key, so ON DUPLICATE KEY UPDATE never fires; clear first.
        if self.content_hash_exists(content_hash, user_id=user_id):
            self._delete_by_content_hash(content_hash, user_id=user_id)

        if self.embedder.enable_batch and hasattr(self.embedder, "async_get_embeddings_batch_and_usage"):
            # Use batch embedding when enabled and supported
            try:
                # Extract content from all documents
                doc_contents = [doc.content for doc in documents]

                # Get batch embeddings and usage
                embeddings, usages = await self.embedder.async_get_embeddings_batch_and_usage(doc_contents)

                # Process documents with pre-computed embeddings
                for j, doc in enumerate(documents):
                    try:
                        if j < len(embeddings):
                            doc.embedding = embeddings[j]
                            doc.usage = usages[j] if j < len(usages) else None
                    except Exception as e:
                        log_error(f"Error assigning batch embedding to document '{doc.name}': {str(e)}")

            except Exception as e:
                # A throttle must not fall back to per-item calls, which would throttle harder.
                is_rate_limit = is_rate_limit_error(e)

                if is_rate_limit:
                    log_error(f"Rate limit detected during batch embedding.: {str(e)}")
                    raise e
                else:
                    log_error(f"Async batch embedding failed, falling back to individual embeddings: {str(e)}")
                    # Fall back to individual embedding
                    embed_tasks = [doc.async_embed(embedder=self.embedder) for doc in documents]
                    results = await asyncio.gather(*embed_tasks, return_exceptions=True)
                    raise_embedding_failures(results)
        else:
            # Use individual embedding
            embed_tasks = [document.async_embed(embedder=self.embedder) for document in documents]
            results = await asyncio.gather(*embed_tasks, return_exceptions=True)
            raise_embedding_failures(results)

        with self.Session.begin() as sess:
            counter = 0
            for document in documents:
                cleaned_content = document.content.replace("\x00", "\ufffd")
                # Include content_hash in ID to ensure uniqueness across different content hashes
                base_id = document.id or md5(cleaned_content.encode()).hexdigest()
                record_id = self._scoped_record_id(base_id, content_hash, user_id)
                _id = record_id

                meta_data_json = json.dumps(document.meta_data)
                usage_json = json.dumps(document.usage)

                # Convert embedding list to SingleStore VECTOR format
                embeddings = f"[{','.join(map(str, document.embedding))}]" if document.embedding else None

                record: Dict[str, Any] = dict(
                    id=_id,
                    name=document.name,
                    meta_data=meta_data_json,
                    content=cleaned_content,
                    embedding=embeddings,
                    usage=usage_json,
                    content_hash=content_hash,
                    content_id=document.content_id,
                )
                # Only name the owner column when the live table has it.
                if self._user_id_column_exists():
                    record["user_id"] = user_id
                update_record = {k: v for k, v in record.items() if k != "id"}

                stmt = mysql.insert(self.table).values(**record).on_duplicate_key_update(**update_record)
                sess.execute(stmt)
                counter += 1
                log_debug(f"Upserted document: {document.name} ({document.meta_data})")

            sess.commit()
            log_debug(f"Committed {counter} documents")

    async def async_search(
        self,
        query: str,
        limit: int = 5,
        filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
        user_id: Optional[str] = None,
    ) -> List[Document]:
        return self.search(query=query, limit=limit, filters=filters, user_id=user_id)

    async def async_drop(self) -> None:
        raise NotImplementedError(f"Async not supported on {self.__class__.__name__}.")

    async def async_exists(self) -> bool:
        raise NotImplementedError(f"Async not supported on {self.__class__.__name__}.")

    async def async_name_exists(self, name: str) -> bool:
        raise NotImplementedError(f"Async not supported on {self.__class__.__name__}.")

    def _delete_by_content_hash(self, content_hash: str, user_id: Optional[str] = None) -> bool:
        """
        Delete documents by their content hash, scoped to user_id when set.

        Args:
            content_hash (str): The content hash to delete.
            user_id (Optional[str]): Delete only this owner's rows. None deletes from the shared
                bucket (user_id IS NULL) alone, so it never wipes an owner's identical-content row.

        Returns:
            bool: True if documents were deleted, False otherwise.
        """
        from sqlalchemy import delete

        # Outside the try so a scoped delete raises instead of returning False.
        scope_to_owner = self._require_owner_column(user_id)
        try:
            with self.Session.begin() as sess:
                stmt = delete(self.table).where(self.table.c.content_hash == content_hash)
                if scope_to_owner:
                    if user_id is not None:
                        stmt = stmt.where(self.table.c.user_id == user_id)
                    else:
                        stmt = stmt.where(self.table.c.user_id.is_(None))
                result = sess.execute(stmt)  # type: ignore
                log_info(
                    f"Deleted {result.rowcount} records with content_hash '{content_hash}' from table '{self.table.name}'."  # type: ignore
                )
                return result.rowcount > 0  # type: ignore
        except Exception as e:
            log_error(f"Error deleting documents with content_hash {content_hash}: {str(e)}")
            return False

    def update_metadata(self, content_id: str, metadata: Dict[str, Any]) -> None:
        """
        Update the metadata for documents with the given content_id.

        Args:
            content_id (str): The content ID to update
            metadata (Dict[str, Any]): The metadata to update
        """
        import json

        try:
            with self.Session.begin() as sess:
                # Find documents with the given content_id. Name only the columns this loop reads:
                # ``select(self.table)`` would include ``user_id``, which a pre-v3 table lacks.
                stmt = select(self.table.c.id, self.table.c.meta_data).where(self.table.c.content_id == content_id)
                result = sess.execute(stmt)  # type: ignore

                updated_count = 0
                for row in result:
                    # Parse existing metadata
                    current_metadata = json.loads(row.meta_data) if row.meta_data else {}

                    # Merge existing metadata with new metadata
                    updated_metadata = current_metadata.copy()
                    updated_metadata.update(metadata)

                    # Also update filters field within the metadata JSON
                    if "filters" not in updated_metadata:
                        updated_metadata["filters"] = {}
                    if isinstance(updated_metadata["filters"], dict):
                        updated_metadata["filters"].update(metadata)
                    else:
                        updated_metadata["filters"] = metadata

                    # Update the document (only meta_data column exists)
                    update_stmt = (
                        update(self.table)
                        .where(self.table.c.id == row.id)
                        .values(meta_data=json.dumps(updated_metadata))
                    )
                    sess.execute(update_stmt)
                    updated_count += 1

                if updated_count == 0:
                    log_debug(f"No documents found with content_id: {content_id}")
                else:
                    log_debug(f"Updated metadata for {updated_count} documents with content_id: {content_id}")

        except Exception as e:
            log_error(f"Error updating metadata for content_id '{content_id}': {str(e)}")
            raise

    def get_supported_search_types(self) -> List[str]:
        """Get the supported search types for this vector database."""
        return []  # SingleStore doesn't use SearchType enum
