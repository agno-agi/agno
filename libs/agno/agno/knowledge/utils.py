import re
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple, Type, TypeVar, Union

from agno.knowledge.reader.base import Reader
from agno.knowledge.reader.reader_factory import ReaderFactory
from agno.knowledge.types import ContentType

if TYPE_CHECKING:
    from agno.knowledge.knowledge import Knowledge
    from agno.remote.base import RemoteKnowledge

_Collection = TypeVar("_Collection", bound="Union[Knowledge, RemoteKnowledge]")

RESERVED_AGNO_KEY = "_agno"
# Metadata key a user sets to record when a document was written, read first by
# rerankers that weight by recency.
RECENCY_METADATA_KEY = "updated_at"
# Metadata key under which a vector db reports the stored last-modified time. Namespaced so
# surfacing it cannot mask a value the user put under RECENCY_METADATA_KEY themselves.
STORE_RECENCY_METADATA_KEY = "_agno_updated_at"


def merge_user_metadata(
    existing: Optional[Dict[str, Any]],
    incoming: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Deep-merge two metadata dicts, preserving the ``_agno`` sub-key from both sides.

    Top-level keys from *incoming* overwrite those in *existing* (except ``_agno``).
    Keys inside ``_agno`` are merged individually so that info added
    after initial source info is not lost.
    """
    if not existing:
        return incoming
    if not incoming:
        return existing

    merged = dict(existing)
    for key, value in incoming.items():
        if key == RESERVED_AGNO_KEY:
            old_agno = merged.get(RESERVED_AGNO_KEY, {}) or {}
            new_agno = value if isinstance(value, dict) else {}
            merged[RESERVED_AGNO_KEY] = {**old_agno, **new_agno}
        else:
            merged[key] = value
    return merged


def set_agno_metadata(
    metadata: Optional[Dict[str, Any]],
    key: str,
    value: Any,
) -> Dict[str, Any]:
    """Set a key under the reserved ``_agno`` namespace in metadata."""
    if metadata is None:
        metadata = {}
    agno_meta = metadata.get(RESERVED_AGNO_KEY, {}) or {}
    agno_meta[key] = value
    metadata[RESERVED_AGNO_KEY] = agno_meta
    return metadata


def get_agno_metadata(
    metadata: Optional[Dict[str, Any]],
    key: str,
) -> Any:
    """Get a key from the reserved ``_agno`` namespace in metadata."""
    if not metadata:
        return None
    agno_meta = metadata.get(RESERVED_AGNO_KEY)
    if not isinstance(agno_meta, dict):
        return None
    return agno_meta.get(key)


def _is_managed_page(file_type: Optional[str], metadata: Optional[Dict[str, Any]]) -> bool:
    """Recognize coordinator rows even when a failed page has no published revision."""
    return file_type in ("page", "source") and bool(get_agno_metadata(metadata, "source_url"))


def strip_agno_metadata(
    metadata: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Return a copy of *metadata* without the reserved ``_agno`` key.

    Useful before sending metadata to the vector DB where only
    user-defined fields should be searchable.
    """
    if not metadata:
        return metadata
    return {k: v for k, v in metadata.items() if k != RESERVED_AGNO_KEY}


def _get_chunker_class(strategy_type):
    """Get the chunker class for a given strategy type without instantiation."""
    from agno.knowledge.chunking.strategy import ChunkingStrategyType

    # Map strategy types to their corresponding classes
    strategy_class_mapping = {
        ChunkingStrategyType.AGENTIC_CHUNKER: lambda: _import_class(
            "agno.knowledge.chunking.agentic", "AgenticChunking"
        ),
        ChunkingStrategyType.CODE_CHUNKER: lambda: _import_class("agno.knowledge.chunking.code", "CodeChunking"),
        ChunkingStrategyType.DOCUMENT_CHUNKER: lambda: _import_class(
            "agno.knowledge.chunking.document", "DocumentChunking"
        ),
        ChunkingStrategyType.RECURSIVE_CHUNKER: lambda: _import_class(
            "agno.knowledge.chunking.recursive", "RecursiveChunking"
        ),
        ChunkingStrategyType.SEMANTIC_CHUNKER: lambda: _import_class(
            "agno.knowledge.chunking.semantic", "SemanticChunking"
        ),
        ChunkingStrategyType.FIXED_SIZE_CHUNKER: lambda: _import_class(
            "agno.knowledge.chunking.fixed", "FixedSizeChunking"
        ),
        ChunkingStrategyType.ROW_CHUNKER: lambda: _import_class("agno.knowledge.chunking.row", "RowChunking"),
        ChunkingStrategyType.MARKDOWN_CHUNKER: lambda: _import_class(
            "agno.knowledge.chunking.markdown", "MarkdownChunking"
        ),
    }

    if strategy_type not in strategy_class_mapping:
        raise ValueError(f"Unknown strategy type: {strategy_type}")

    return strategy_class_mapping[strategy_type]()


def _import_class(module_name: str, class_name: str):
    """Dynamically import a class from a module."""
    import importlib

    module = importlib.import_module(module_name)
    return getattr(module, class_name)


def get_read_time_availability(
    reader_class: Type[Reader],
) -> Tuple[List[ContentType], Dict[str, List[str]]]:
    """Split a reader's supported content types into what it can and cannot read here.

    Returns ``(available, unavailable)`` where ``unavailable`` maps a content type value to the
    declared packages it needs that are not installed. A reader that declares no read-time
    requirements, or whose class does not answer, reports everything as available.
    """
    try:
        supported = reader_class.get_supported_content_types()
    except Exception:
        return [], {}

    try:
        available = reader_class.get_available_content_types()
        unavailable = {
            content_type.value: reader_class.get_missing_read_time_packages(content_type)
            for content_type in supported
            if content_type not in available
        }
    except Exception:
        return supported, {}

    return available, unavailable


def _missing_read_time_dependencies_message(reader_id: str, reader_class: Type[Reader]) -> str:
    """The message for a reader whose every content type needs a package that is not installed."""
    missing = reader_class.get_missing_read_time_packages()
    packages = ", ".join(f"`{package}`" for package in missing)
    return (
        f"Reader '{reader_id}' has missing dependencies: {packages} not installed. "
        f"Please install it via `pip install {' '.join(missing)}`."
    )


def get_reader_info(reader_key: str) -> Dict:
    """Get information about a reader without instantiating it.

    Uses class methods and static metadata from ReaderFactory to avoid
    the overhead of creating reader instances.
    """
    try:
        # Get the reader CLASS without instantiation
        reader_class = ReaderFactory.get_reader_class(reader_key)

        # Get metadata from static registry (no instantiation needed)
        metadata = ReaderFactory.READER_METADATA.get(reader_key, {})

        # Call class methods directly (no instance needed)
        supported_strategies = reader_class.get_supported_chunking_strategies()  # type: ignore[attr-defined]
        supported_content_types = reader_class.get_supported_content_types()  # type: ignore[attr-defined]
    except ImportError as e:
        # Skip readers with missing dependencies
        raise ValueError(f"Reader '{reader_key}' has missing dependencies: {str(e)}")
    except Exception as e:
        raise ValueError(f"Unknown reader: {reader_key}. Error: {str(e)}")

    # Raised outside the block above on purpose: inside it, the catch-all would relabel a
    # missing engine as an unknown reader, and that relabelled text is what operators read.
    available_content_types, unavailable_content_types = get_read_time_availability(reader_class)
    if supported_content_types and not available_content_types:
        raise ValueError(_missing_read_time_dependencies_message(reader_key, reader_class))

    # A reader whose class methods return something other than the enums still has to be
    # skipped rather than take the whole config response down with it.
    try:
        return {
            "id": reader_key,
            "name": metadata.get("name", reader_class.__name__),
            "description": metadata.get("description", f"{reader_class.__name__} reader"),
            "chunking_strategies": [strategy.value for strategy in supported_strategies],
            "content_types": [ct.value for ct in available_content_types],
            "unavailable_content_types": unavailable_content_types,
        }
    except Exception as e:
        raise ValueError(f"Unknown reader: {reader_key}. Error: {str(e)}")


def get_reader_info_from_instance(reader: Reader, reader_id: str) -> Dict:
    """Get information about a reader instance."""
    try:
        reader_class = reader.__class__
        supported_strategies = reader_class.get_supported_chunking_strategies()
        supported_content_types = reader_class.get_supported_content_types()
    except Exception as e:
        raise ValueError(f"Failed to get info for reader '{reader_id}': {str(e)}")

    # An instance takes precedence over the factory entry with the same id, so it has to apply
    # the same read-time filter -- otherwise a cached ExcelReader re-advertises what the
    # factory path just stopped advertising.
    available_content_types, unavailable_content_types = get_read_time_availability(reader_class)
    if supported_content_types and not available_content_types:
        raise ValueError(_missing_read_time_dependencies_message(reader_id, reader_class))

    # A reader whose class methods return something other than the enums still has to be
    # skipped rather than take the whole config response down with it.
    try:
        return {
            "id": reader_id,
            # Reader.__init__ assigns both, so the attribute is present and often None.
            "name": getattr(reader, "name", None) or reader_class.__name__,
            "description": getattr(reader, "description", None) or f"Custom {reader_class.__name__}",
            "chunking_strategies": [strategy.value for strategy in supported_strategies],
            "content_types": [ct.value for ct in available_content_types],
            "unavailable_content_types": unavailable_content_types,
        }
    except Exception as e:
        raise ValueError(f"Failed to get info for reader '{reader_id}': {str(e)}")


def _first_backticked_token(text: str) -> Optional[str]:
    """The first backticked token in an import failure, which is where agno puts the package.

    Wording varies -- "`pypdf` not installed" against "The `bs4` package is not installed" --
    but the package name is the first backticked token in both. This is a hint: the caller
    always keeps the verbatim message alongside it.
    """
    match = re.search(r"`([A-Za-z0-9_.\-]+)`", text)
    return match.group(1) if match else None


def _missing_packages_for(reader_class: Type[Reader], reason: str) -> List[str]:
    """What a reader needs, from its own declaration when it has one, else from the message."""
    try:
        declared = reader_class.get_missing_read_time_packages()
    except Exception:
        declared = []
    if declared:
        return declared
    package = _first_backticked_token(reason)
    return [package] if package else []


def get_readers_availability(knowledge_instance: Optional[Any] = None) -> Tuple[List[Dict], List[Dict]]:
    """One sweep over every reader, answering both halves of the question.

    Returns ``(available, unavailable)``. The sweep imports each reader module, so callers that
    need both -- the config route needs the readers, the content-type mapping and the
    unavailable list -- should take them from here rather than sweeping repeatedly.

    ``unavailable`` covers factory readers, whose id is stable and whose packages an operator
    can install. Each entry carries ``id``, ``name``, ``description``, ``missing_packages`` and
    ``reason``; ``missing_packages`` comes from the reader's own declaration when it declares
    what it needs, otherwise from a best-effort read of the framework's message, which
    ``reason`` always carries verbatim, install instruction included.
    """
    readers_info: List[Dict] = []
    unavailable_info: List[Dict] = []
    seen_ids: set = set()

    # 1. Add custom readers FIRST (they take precedence over factory readers)
    if knowledge_instance is not None:
        custom_readers = knowledge_instance.get_readers()
        if isinstance(custom_readers, dict):
            for reader_id, reader in custom_readers.items():
                # Reserved before the probe, not after it. This reader is the one the runtime
                # resolves for this id, so a factory reader of the same name must not take its
                # place in the advertisement when it turns out to be unusable -- that would
                # promise a reader no upload will ever reach.
                seen_ids.add(reader_id)
                try:
                    readers_info.append(get_reader_info_from_instance(reader, reader_id))
                    continue
                except ValueError as e:
                    reason = str(e)

                unavailable_info.append(
                    {
                        "id": reader_id,
                        "name": getattr(reader, "name", None) or reader.__class__.__name__,
                        "description": getattr(reader, "description", None),
                        "missing_packages": _missing_packages_for(reader.__class__, reason),
                        "reason": reason,
                    }
                )

    # 2. Add factory readers (skip if custom reader with same ID already exists)
    for key in ReaderFactory.get_all_reader_keys():
        if key in seen_ids:
            # Custom reader with this ID already added, skip factory version
            continue
        try:
            readers_info.append(get_reader_info(key))
            continue
        except ValueError as e:
            reason = str(e)

        missing_packages = ReaderFactory.get_missing_read_time_packages(key)
        if not missing_packages:
            package = _first_backticked_token(reason)
            missing_packages = [package] if package else []

        # The class is by definition not importable for a module-scope failure, so the static
        # metadata is the only name and description available here.
        metadata = ReaderFactory.READER_METADATA.get(key, {})
        unavailable_info.append(
            {
                "id": key,
                "name": metadata.get("name"),
                "description": metadata.get("description"),
                "missing_packages": missing_packages,
                "reason": reason,
            }
        )

    return readers_info, unavailable_info


def get_all_readers_info(knowledge_instance: Optional[Any] = None) -> List[Dict]:
    """Get information about all available readers, including custom readers from a Knowledge instance.

    Custom readers are added first and take precedence over factory readers with the same ID.

    Args:
        knowledge_instance: Optional Knowledge instance to include custom readers from.

    Returns:
        List of reader info dictionaries (custom readers first, then factory readers).
    """
    return get_readers_availability(knowledge_instance)[0]


def get_unavailable_readers_info() -> List[Dict]:
    """Factory readers that cannot be used in this install, with why.

    See :func:`get_readers_availability`, which answers this and the available half in one
    sweep; prefer it when you need both.
    """
    return get_readers_availability()[1]


def get_unavailable_chunkers_info() -> List[Dict]:
    """Chunking strategies that cannot be used in this install, with why.

    Same shape as :func:`get_unavailable_readers_info`, keyed by ``id`` on the chunker key.
    """
    from agno.knowledge.chunking.strategy import ChunkingStrategyType

    unavailable_info = []

    for strategy_type in ChunkingStrategyType:
        key = strategy_type.value
        try:
            get_chunker_info(key)
            continue
        except ValueError as e:
            reason = str(e)

        package = _first_backticked_token(reason)
        unavailable_info.append(
            {
                "id": key,
                "name": key,
                "description": None,
                "missing_packages": [package] if package else [],
                "reason": reason,
            }
        )

    return unavailable_info


def get_content_types_to_readers_mapping(
    knowledge_instance: Optional[Any] = None, readers_info: Optional[List[Dict]] = None
) -> Dict[str, List[str]]:
    """Get mapping of content types to list of reader IDs that support them.

    Args:
        knowledge_instance: Optional Knowledge instance to include custom readers from.
        readers_info: Optional result of a sweep the caller already ran, to avoid repeating it.

    Returns:
        Dictionary mapping content type strings (ContentType enum values) to list of reader IDs.
    """
    content_type_mapping: Dict[str, List[str]] = {}
    if readers_info is None:
        readers_info = get_all_readers_info(knowledge_instance)
    for reader_info in readers_info:
        reader_id = reader_info["id"]
        content_types = reader_info.get("content_types", [])

        for content_type in content_types:
            if content_type not in content_type_mapping:
                content_type_mapping[content_type] = []
            # Avoid duplicates
            if reader_id not in content_type_mapping[content_type]:
                content_type_mapping[content_type].append(reader_id)

    return content_type_mapping


def get_chunker_info(chunker_key: str) -> Dict:
    """Get information about a chunker without instantiating it."""
    try:
        # Use chunking strategies directly
        from agno.knowledge.chunking.strategy import ChunkingStrategyType

        try:
            # Use the chunker key directly as the strategy type value
            strategy_type = ChunkingStrategyType.from_string(chunker_key)

            # Get class directly without instantiation
            chunker_class = _get_chunker_class(strategy_type)

            # Extract class information
            class_name = chunker_class.__name__
            docstring = chunker_class.__doc__ or f"{class_name} chunking strategy"

            # Check class __init__ signature for chunk_size and overlap parameters
            metadata = {}
            import inspect

            try:
                sig = inspect.signature(chunker_class.__init__)
                param_names = set(sig.parameters.keys())

                # If class has chunk_size or max_chunk_size parameter, set default chunk_size
                if "chunk_size" in param_names or "max_chunk_size" in param_names:
                    metadata["chunk_size"] = 5000

                # If class has overlap parameter, set default overlap
                if "overlap" in param_names:
                    metadata["chunk_overlap"] = 0
            except Exception:
                # If we can't inspect, skip metadata
                pass

            return {
                "key": chunker_key,
                "class_name": class_name,
                "name": chunker_key,
                "description": docstring.strip(),
                "strategy_type": strategy_type.value,
                "metadata": metadata,
            }
        except ValueError:
            raise ValueError(f"Unknown chunker key: {chunker_key}")

    except ImportError as e:
        # Skip chunkers with missing dependencies
        raise ValueError(f"Chunker '{chunker_key}' has missing dependencies: {str(e)}")
    except Exception as e:
        raise ValueError(f"Unknown chunker: {chunker_key}. Error: {str(e)}")


def get_all_content_types() -> List[ContentType]:
    """Get all available content types as ContentType enums."""
    return list(ContentType)


def get_all_chunkers_info() -> List[Dict]:
    """Get information about all available chunkers."""
    chunkers_info = []

    from agno.knowledge.chunking.strategy import ChunkingStrategyType

    keys = [strategy_type.value for strategy_type in ChunkingStrategyType]

    for key in keys:
        try:
            chunker_info = get_chunker_info(key)
            chunkers_info.append(chunker_info)
        except ValueError:
            # A chunker whose optional dependency is absent is simply not offered.
            # That is the normal shape of a lean install, not a fault to report.
            continue
    return chunkers_info


def _valid_knowledge_id(value: Optional[str]) -> bool:
    # IDs appear in both URL paths and resource-scoped permissions. In particular,
    # '*' would grant access to every collection and ':' separates scope fields.
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value) is not None


def _knowledge_catalog_key(knowledge: "Union[Knowledge, RemoteKnowledge]") -> Tuple[str, str, str]:
    """Return the name, database ID and content table used for catalog isolation."""
    db = knowledge.contents_db
    if db is None or not db.id:
        raise ValueError("Provide a name, an explicit id or Knowledge(db=...) to generate a collection ID")
    name = getattr(knowledge, "name", None) or f"knowledge_{db.id}"
    return name, db.id, getattr(db, "knowledge_table_name", None) or "unknown"


def _generate_knowledge_id(name: str, db_id: str, table_name: str) -> str:
    """Preserve the catalog ID for names unsuitable for scopes and for remote proxies."""
    import hashlib

    id_seed = f"{db_id}:{table_name}:{name}"
    # Use SHA256 instead of MD5 for FIPS compliance
    hash_hex = hashlib.sha256(id_seed.encode()).hexdigest()
    return f"{hash_hex[:8]}-{hash_hex[8:12]}-{hash_hex[12:16]}-{hash_hex[16:20]}-{hash_hex[20:32]}"


class _KnowledgeConflict(ValueError):
    """Two collections cannot be safely exposed together."""


def _knowledge_inventory(instances: Iterable[_Collection]) -> Tuple[Dict[str, _Collection], Dict[str, str]]:
    """Return unambiguous bindings and diagnostics keyed by every conflicting ID."""
    from agno.knowledge._page_knowledge import _PageKnowledge
    from agno.knowledge.knowledge import Knowledge

    result: Dict[str, _Collection] = {}
    conflicts: Dict[str, str] = {}
    catalogs: Dict[Tuple[str, str, str], List[Tuple[str, _Collection]]] = {}
    namespaces: Dict[Tuple[str, str, str], Tuple[str, _Collection]] = {}
    for kb in instances:
        if not getattr(kb.contents_db, "id", None):
            continue
        key = _knowledge_catalog_key(kb)
        name, db_id, table = key
        # RemoteKnowledge.knowledge_id selects a collection on the upstream server.
        ident = kb.id if isinstance(kb, Knowledge) else _generate_knowledge_id(*key)
        assert ident is not None
        existing = result.get(ident)
        if existing is kb:
            continue
        if existing is None:
            result[ident] = kb
        else:
            other_name = _knowledge_catalog_key(existing)[0]
            conflicts[ident] = (
                f"Duplicate knowledge ID '{ident}' for '{other_name}' and '{name}'. "
                "Pass a distinct id explicitly for each collection."
            )

        # Keep checking storage even after an ID clash. Another collection
        # can share the same content under a different ID.
        catalog = (kb.name or "", db_id, table) if isinstance(kb, Knowledge) else key
        catalogs.setdefault(catalog, []).append((ident, kb))
        if isinstance(kb, _PageKnowledge):
            assert kb.page_store is not None
            scope = (kb.page_store.namespace, db_id, table)
            previous_id, previous = namespaces.setdefault(scope, (ident, kb))
            if previous is not kb:
                conflicts[previous_id] = conflicts[ident] = (
                    f"Duplicate knowledge namespace '{scope[0]}' in table '{table}'. "
                    "Use distinct storage namespaces for managed collections."
                )

    # Managed sites use namespaces, but an ordinary collection with the same
    # name would list the sites' rows. Check the whole group in either order.
    for (name, _, table), group in catalogs.items():
        if len(group) > 1 and not all(isinstance(kb, _PageKnowledge) for _, kb in group):
            for ident, _ in group:
                conflicts[ident] = (
                    f"Duplicate knowledge instances detected: '{name}' in table '{table}'. "
                    "Give ordinary collections in the same table distinct names. Changing id alone cannot isolate content."
                )

    for ident in conflicts:
        result.pop(ident)
    return result, conflicts


def _index_knowledge(instances: Iterable[_Collection]) -> Dict[str, _Collection]:
    """A standalone management toolkit requires an unambiguous selection."""
    live, conflicts = _knowledge_inventory(instances)
    if conflicts:
        raise _KnowledgeConflict(next(iter(conflicts.values())))
    return live
