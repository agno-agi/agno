"""Documentation sites backed by coordinated PostgreSQL page storage."""

from agno.knowledge._page_knowledge import _SETUP_EXECUTOR as _SETUP_EXECUTOR
from agno.knowledge._page_knowledge import _PageKnowledge


class DocsKnowledge(_PageKnowledge):
    """Index an llms.txt documentation site and serve its published Markdown.

    Pass a synchronous PostgresDb and the site root or llms.txt URL.
    Refresh holds a PostgreSQL session lock across transactions. Use a direct
    endpoint or create_postgres_engine(..., pooler_mode="session") with a
    session pool, even when the rest of the app uses transaction pooling.
    The first read or refresh prepares storage. Call setup() or asetup()
    to validate it at startup. Reads never fetch the site.

    Use .id for AgentOS routes and permissions. An explicit id also seeds
    the default namespace and vector table. Without one, storage follows
    the site URL and the collection ID follows the name. If you omit the
    name too, the URL supplies a stable default name. A legacy id that is
    unsafe in scopes still seeds storage and the public ID is generated.
    Set namespace, files_table and vectors_table to reuse existing storage.
    For custom adapters configure the corresponding names on page_store or
    vector_db instead. An explicit transform replaces format. Custom callables
    require a manual index_version.

    Set search_result_format once for search_tool(), context() and page results
    from get_tools(). Pass a different format to any of them to override it.

    Use a trusted site URL. HTTP is supported on loopback and
    host.docker.internal for development. Other sites require public HTTPS.

    Use refresh() and its async and streaming variants to update the index.
    They call the inherited sync_pages() with this collection's url, public_url,
    transform and index_version. Calling sync_pages() directly with other values
    is rejected for a different URL and re-embeds the site for a different
    transform or version.
    """
