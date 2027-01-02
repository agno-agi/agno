"""Managed knowledge for public websites."""

from agno.knowledge._page_knowledge import _PageKnowledge
from agno.knowledge.reader.utils.public_fetch import public_url


class WebsiteKnowledge(_PageKnowledge):
    """Synchronize a public HTTPS site and search its published pages.

    Pass a site root, section or Markdown URL and a synchronous PostgresDb using a
    direct or session-pooled connection. Call refresh() or arefresh() after
    deployment. Reads use only the published index. A partial refresh keeps
    failed pages and skips pruning.

    Use .id for AgentOS routes and permissions. An explicit id also seeds
    the default namespace and vector table. Without one, storage follows
    the site URL and the collection ID follows the name. If you omit the
    name too, the URL supplies a stable default name. A legacy id that is
    unsafe in scopes still seeds storage and the public ID is generated.

    Use search_tool() and read_tool() together. Pass the site path and
    revision from a search hit to the read tool to read that exact revision.
    """

    _prefix = "website"
    _search_description = (
        "Search the published website by question or keyword. Read a result using its path and revision."
    )

    @property
    def _page_source(self):
        # Serving an existing index should not require HTML parsing dependencies.
        from agno.knowledge.page._website_source import WebsitePageSource

        return WebsitePageSource

    def _site_url(self, url: str) -> str:
        root = super()._site_url(url)
        return root.removesuffix("/sitemap.md").removesuffix("/sitemap.xml")

    def _discovery_url(self) -> str:
        if public_url(self.url).scheme != "https":
            raise ValueError("WebsiteKnowledge requires a public HTTPS site")
        return self.url if self.url.endswith(".md") else self.url + "/"
