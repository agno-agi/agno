"""HTTP extraction with redirect guards."""

import asyncio
from typing import List, Optional

import httpx

from agno.knowledge.fetcher.base import FetchedPage
from agno.knowledge.reader.utils.url_validation import (
    is_host_allowed,
    make_async_redirect_guard,
    make_redirect_guard,
)

try:
    from bs4 import BeautifulSoup  # noqa: F401
except ImportError:
    raise ImportError("The `bs4` package is not installed. Please install it via `pip install beautifulsoup4`.")

_TEXT_CONTENT_TYPES = ("text/plain", "text/markdown")


def extract_page_text(html: str) -> str:
    """Main-content text from an HTML page: chrome removed, block structure kept as newlines."""
    soup = BeautifulSoup(html, "html.parser")
    for element in soup(["script", "style", "nav", "header", "footer", "aside"]):
        element.decompose()
    main = soup.find("main") or soup.find("article") or soup.find(role="main") or soup.body or soup
    return main.get_text(separator="\n", strip=True)


def extract_page_title(html: str) -> Optional[str]:
    soup = BeautifulSoup(html, "html.parser")
    if soup.title and soup.title.string:
        return soup.title.string.strip() or None
    return None


def _pdf_page_text(url: str, raw: bytes) -> FetchedPage:
    """Extract a PDF's text as one page. Needs the ``pdf`` extra; absence is a page
    error naming the install, never an exception through the read."""
    import io

    try:
        from agno.knowledge.reader.pdf_reader import PDFReader
    except ImportError:
        return FetchedPage(url=url, error="pdf support requires the `agno[pdf]` extra (pypdf)", extractor="httpx")
    try:
        documents = PDFReader(chunk=False).read(io.BytesIO(raw), name=url)
    except Exception as e:
        return FetchedPage(url=url, error=f"pdf: {type(e).__name__}: {e}"[:300], extractor="httpx")
    text = "\n\n".join(doc.content for doc in documents if doc.content)
    if not text:
        return FetchedPage(url=url, error="empty", extractor="httpx")
    return FetchedPage(url=url, content=text, extractor="httpx")


def _is_html(content_type: str, body: str) -> bool:
    return content_type == "text/html" or body.lstrip()[:15].lower().startswith(("<!doctype", "<html"))


def _page_from_response(url: str, response: httpx.Response) -> FetchedPage:
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type == "application/pdf" or response.content[:5] == b"%PDF-":
        page = _pdf_page_text(url, response.content)
        if page.error:
            return page
    else:
        body = response.text
        if content_type in _TEXT_CONTENT_TYPES:
            page = FetchedPage(url=url, content=body, extractor="httpx")
        elif _is_html(content_type, body):
            page = FetchedPage(
                url=url, content=extract_page_text(body), title=extract_page_title(body), extractor="httpx"
            )
        else:
            return FetchedPage(url=url, error=f"not-html ({content_type or 'unknown content type'})", extractor="httpx")
    if not page.content:
        return FetchedPage(url=url, title=page.title, error="empty", extractor="httpx")
    return page


def _failure_reason(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    return f"{type(exc).__name__}: {exc}"


class HttpxPageFetcher:
    """The fetcher that always works: httpx + BeautifulSoup, no key, no crawl delay.

    Fetching a list the caller already chose is not crawling, so there is no politeness sleep;
    ``concurrency`` bounds how many requests are in flight at once instead.
    """

    extractor_id = "httpx"

    def __init__(self, *, concurrency: int = 8, timeout: int = 30, proxy: Optional[str] = None):
        self.concurrency = concurrency
        self.timeout = timeout
        self.proxy = proxy

    def _fetch_one(self, client: httpx.Client, url: str, allowed_hosts: Optional[List[str]]) -> FetchedPage:
        if not is_host_allowed(url, allowed_hosts):
            return FetchedPage(url=url, error="off-host", extractor=self.extractor_id)
        try:
            response = client.get(url, follow_redirects=True)
            response.raise_for_status()
            page = _page_from_response(url, response)
        except Exception as e:
            page = FetchedPage(url=url, error=_failure_reason(e), extractor=self.extractor_id)
        page.attempts.append({"extractor": self.extractor_id, "outcome": page.error or "ok"})
        return page

    def fetch_many(self, urls: List[str], *, allowed_hosts: Optional[List[str]] = None) -> List[FetchedPage]:
        guard = make_redirect_guard(allowed_hosts)
        event_hooks = {"request": [guard]} if guard else None
        with httpx.Client(timeout=self.timeout, proxy=self.proxy, event_hooks=event_hooks) as client:  # type: ignore[arg-type]
            return [self._fetch_one(client, url, allowed_hosts) for url in urls]

    async def afetch_many(self, urls: List[str], *, allowed_hosts: Optional[List[str]] = None) -> List[FetchedPage]:
        guard = make_async_redirect_guard(allowed_hosts)
        event_hooks = {"request": [guard]} if guard else None
        semaphore = asyncio.Semaphore(self.concurrency)

        async with httpx.AsyncClient(timeout=self.timeout, proxy=self.proxy, event_hooks=event_hooks) as client:  # type: ignore[arg-type]

            async def fetch_one(url: str) -> FetchedPage:
                if not is_host_allowed(url, allowed_hosts):
                    return FetchedPage(url=url, error="off-host", extractor=self.extractor_id)
                async with semaphore:
                    try:
                        response = await client.get(url, follow_redirects=True)
                        response.raise_for_status()
                        page = _page_from_response(url, response)
                    except Exception as e:
                        page = FetchedPage(url=url, error=_failure_reason(e), extractor=self.extractor_id)
                page.attempts.append({"extractor": self.extractor_id, "outcome": page.error or "ok"})
                return page

            return list(await asyncio.gather(*[fetch_one(url) for url in urls]))
