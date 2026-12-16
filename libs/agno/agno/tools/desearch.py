import asyncio
import ipaddress
import json
import socket
from datetime import datetime
from os import getenv
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple, Union
from urllib.parse import urljoin, urlsplit

import httpx

from agno.tools import Toolkit
from agno.utils.log import log_debug, log_error

DEFAULT_BASE_URL = "https://api.desearch.ai"

# Special-use names that never resolve on the public internet: RFC 6761 (.localhost),
# RFC 6762 (.local), RFC 8375 (.home.arpa) and the private-use .internal TLD.
INTERNAL_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")

REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 3


class DesearchTools(Toolkit):
    """Web search, AI search, page extraction, and X (Twitter) search powered by Desearch.

    Provides access to the Desearch REST API using ``httpx`` (already an Agno dependency):
    - ``web_search``: SERP web search via ``GET /web``
    - ``ai_search``: Ranked search with matching passages and optional cited summary via ``POST /search``
    - ``extract_url``: Page content extraction as markdown via ``GET /web/extract``
    - ``x_search``: X (Twitter) post search via ``GET /twitter``
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        enable_web_search: bool = True,
        enable_ai_search: bool = True,
        enable_extract: bool = False,
        enable_x_search: bool = False,
        all: bool = False,
        max_results: int = 5,
        max_snippet_chars: int = 500,
        format: Literal["json", "markdown"] = "markdown",
        include_summary: bool = False,
        timeout: int = 30,
        **kwargs: Any,
    ) -> None:
        """Initialize DesearchTools.

        Args:
            api_key: Desearch API key. Falls back to the ``DESEARCH_API_KEY`` environment variable.
            base_url: Desearch API base URL. Falls back to ``DESEARCH_API_URL``, then
                ``https://api.desearch.ai``. Must use ``https://``.
            enable_web_search: Register the ``web_search`` tool. Defaults to True.
            enable_ai_search: Register the ``ai_search`` tool. Defaults to True.
            enable_extract: Register the ``extract_url`` tool. Defaults to False.
            enable_x_search: Register the ``x_search`` tool. Defaults to False.
            all: Register all available tools regardless of individual flags. Defaults to False.
            max_results: Default maximum number of results to return. Defaults to 5.
            max_snippet_chars: Truncate snippets/passages to this many characters. Defaults to 500.
                Set to 0 for no truncation.
            format: Output format for search results (``"markdown"`` or ``"json"``).
                Defaults to ``"markdown"``.
            include_summary: Whether ``ai_search`` requests an API-generated summary with
                citations by default. Defaults to False.
            timeout: HTTP request timeout in seconds. Defaults to 30.
            **kwargs: Additional arguments forwarded to ``Toolkit``.
        """
        self.api_key: Optional[str] = api_key if api_key is not None else getenv("DESEARCH_API_KEY")
        if not (self.api_key or "").strip():
            log_error("DESEARCH_API_KEY not set. Please set DESEARCH_API_KEY or pass api_key.")

        raw_base_url = (base_url or getenv("DESEARCH_API_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
        self.base_url: str = self._validate_base_url(raw_base_url)

        if format not in ("json", "markdown"):
            raise ValueError(f"Unsupported format {format!r}. Expected 'json' or 'markdown'.")

        self.max_results: int = max_results
        self.max_snippet_chars: int = max_snippet_chars
        self.format: Literal["json", "markdown"] = format
        self.include_summary: bool = include_summary
        self.timeout: int = timeout

        tools: List[Any] = []
        async_tools: List[Tuple[Callable[..., Any], str]] = []
        if enable_web_search or all:
            tools.append(self.web_search)
            async_tools.append((self.aweb_search, "web_search"))
        if enable_ai_search or all:
            tools.append(self.ai_search)
            async_tools.append((self.aai_search, "ai_search"))
        if enable_extract or all:
            tools.append(self.extract_url)
            async_tools.append((self.aextract_url, "extract_url"))
        if enable_x_search or all:
            tools.append(self.x_search)
            async_tools.append((self.ax_search, "x_search"))

        super().__init__(name="desearch_tools", tools=tools, async_tools=async_tools, **kwargs)

    # ------------------------------------------------------------------
    # Public tool methods (sync + async)
    # ------------------------------------------------------------------

    def web_search(self, query: str, max_results: Optional[int] = None) -> str:
        """Search the web using Desearch SERP web search.

        Args:
            query: Search query string.
            max_results: Maximum number of results to return. Defaults to the toolkit's ``max_results``.

        Returns:
            Formatted search results as markdown or JSON, or an actionable error message.
        """
        limit = self.max_results if max_results is None else max_results
        if err := self._precheck_search(query, limit):
            return err
        if limit == 0:
            return "No results found."

        try:
            endpoint = f"{self._resolved_base_url()}/web"
            log_debug(f"Searching Desearch web for: {query}")
            response = self._request_sync("GET", endpoint, params={"query": query})
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error performing web search: {e}")
            log_error(msg)
            return msg

        return self._parse_web_search_response(query, response, limit)

    async def aweb_search(self, query: str, max_results: Optional[int] = None) -> str:
        """Asynchronously search the web using Desearch SERP web search.

        Args:
            query: Search query string.
            max_results: Maximum number of results to return. Defaults to the toolkit's ``max_results``.

        Returns:
            Formatted search results as markdown or JSON, or an actionable error message.
        """
        limit = self.max_results if max_results is None else max_results
        if err := self._precheck_search(query, limit):
            return err
        if limit == 0:
            return "No results found."

        try:
            endpoint = f"{self._resolved_base_url()}/web"
            log_debug(f"Searching Desearch web for: {query}")
            response = await self._request_async("GET", endpoint, params={"query": query})
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error performing web search: {e}")
            log_error(msg)
            return msg

        return self._parse_web_search_response(query, response, limit)

    def ai_search(
        self,
        query: str,
        max_results: Optional[int] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        include_summary: Optional[bool] = None,
    ) -> str:
        """Search the web with Desearch AI search, returning ranked pages and matching passages.

        Args:
            query: Search query string.
            max_results: Maximum number of results to return. Defaults to the toolkit's ``max_results``.
            start_date: Optional earliest publication date filter in ``YYYY-MM-DD`` format.
            end_date: Optional latest publication date filter in ``YYYY-MM-DD`` format.
            include_summary: Whether to include an API-generated summary with numbered citations.
                Defaults to the toolkit's ``include_summary``.

        Returns:
            Ranked pages, best-matching passages, and optional cited summary as markdown or JSON.
        """
        limit = self.max_results if max_results is None else max_results
        use_summary = self.include_summary if include_summary is None else include_summary
        if err := self._precheck_ai_search(query, limit, start_date, end_date):
            return err
        if limit == 0 and not use_summary:
            return "No results found."

        payload = self._ai_search_payload(query, limit, start_date, end_date, use_summary)
        try:
            endpoint = f"{self._resolved_base_url()}/search"
            log_debug(f"Running Desearch AI search for: {query}")
            response = self._request_sync("POST", endpoint, json_body=payload)
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error performing AI search: {e}")
            log_error(msg)
            return msg

        return self._parse_ai_search_response(query, response, limit)

    async def aai_search(
        self,
        query: str,
        max_results: Optional[int] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        include_summary: Optional[bool] = None,
    ) -> str:
        """Asynchronously search the web with Desearch AI search.

        Args:
            query: Search query string.
            max_results: Maximum number of results to return. Defaults to the toolkit's ``max_results``.
            start_date: Optional earliest publication date filter in ``YYYY-MM-DD`` format.
            end_date: Optional latest publication date filter in ``YYYY-MM-DD`` format.
            include_summary: Whether to include an API-generated summary with numbered citations.
                Defaults to the toolkit's ``include_summary``.

        Returns:
            Ranked pages, best-matching passages, and optional cited summary as markdown or JSON.
        """
        limit = self.max_results if max_results is None else max_results
        use_summary = self.include_summary if include_summary is None else include_summary
        if err := self._precheck_ai_search(query, limit, start_date, end_date):
            return err
        if limit == 0 and not use_summary:
            return "No results found."

        payload = self._ai_search_payload(query, limit, start_date, end_date, use_summary)
        try:
            endpoint = f"{self._resolved_base_url()}/search"
            log_debug(f"Running Desearch AI search for: {query}")
            response = await self._request_async("POST", endpoint, json_body=payload)
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error performing AI search: {e}")
            log_error(msg)
            return msg

        return self._parse_ai_search_response(query, response, limit)

    def extract_url(self, url: str) -> str:
        """Extract the main content of a web page as Markdown via Desearch.

        Args:
            url: Public HTTP or HTTPS URL of the page to extract.

        Returns:
            Extracted page content as Markdown, or an actionable error message.
        """
        if err := self._api_key_error():
            return err
        if target_err := self._validate_target_url(url):
            return target_err

        try:
            endpoint = f"{self._resolved_base_url()}/web/extract"
            log_debug(f"Extracting URL via Desearch: {url}")
            response = self._request_sync("GET", endpoint, params={"url": url, "format": "markdown"})
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error extracting URL: {e}")
            log_error(msg)
            return msg

        return self._parse_extract_response(url, response)

    async def aextract_url(self, url: str) -> str:
        """Asynchronously extract the main content of a web page as Markdown via Desearch.

        Args:
            url: Public HTTP or HTTPS URL of the page to extract.

        Returns:
            Extracted page content as Markdown, or an actionable error message.
        """
        if err := self._api_key_error():
            return err
        # Target validation resolves DNS; keep blocking socket lookup off the event loop.
        if target_err := await asyncio.to_thread(self._validate_target_url, url):
            return target_err

        try:
            endpoint = f"{self._resolved_base_url()}/web/extract"
            log_debug(f"Extracting URL via Desearch: {url}")
            response = await self._request_async("GET", endpoint, params={"url": url, "format": "markdown"})
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error extracting URL: {e}")
            log_error(msg)
            return msg

        return self._parse_extract_response(url, response)

    def x_search(self, query: str, sort: str = "Top", max_results: Optional[int] = None) -> str:
        """Search X (Twitter) posts using Desearch.

        Args:
            query: X search query string.
            sort: Sort order, either ``"Top"`` or ``"Latest"``. Defaults to ``"Top"``.
            max_results: Maximum number of posts to return. Defaults to the toolkit's ``max_results``.

        Returns:
            Matching X posts with author, date, link, and engagement counts, or an error message.
        """
        limit = self.max_results if max_results is None else max_results
        if err := self._precheck_x_search(query, sort, limit):
            return err
        if limit == 0:
            return "No results found."

        normalized_sort = "Top" if sort.strip().lower() == "top" else "Latest"
        params = self._x_search_params(query, normalized_sort, limit)
        try:
            endpoint = f"{self._resolved_base_url()}/twitter"
            log_debug(f"Searching X via Desearch for: {query}")
            response = self._request_sync("GET", endpoint, params=params)
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error performing X search: {e}")
            log_error(msg)
            return msg

        return self._parse_x_search_response(query, normalized_sort, response, limit)

    async def ax_search(self, query: str, sort: str = "Top", max_results: Optional[int] = None) -> str:
        """Asynchronously search X (Twitter) posts using Desearch.

        Args:
            query: X search query string.
            sort: Sort order, either ``"Top"`` or ``"Latest"``. Defaults to ``"Top"``.
            max_results: Maximum number of posts to return. Defaults to the toolkit's ``max_results``.

        Returns:
            Matching X posts with author, date, link, and engagement counts, or an error message.
        """
        limit = self.max_results if max_results is None else max_results
        if err := self._precheck_x_search(query, sort, limit):
            return err
        if limit == 0:
            return "No results found."

        normalized_sort = "Top" if sort.strip().lower() == "top" else "Latest"
        params = self._x_search_params(query, normalized_sort, limit)
        try:
            endpoint = f"{self._resolved_base_url()}/twitter"
            log_debug(f"Searching X via Desearch for: {query}")
            response = await self._request_async("GET", endpoint, params=params)
        except (httpx.HTTPError, ValueError) as e:
            msg = self._sanitize(f"Error performing X search: {e}")
            log_error(msg)
            return msg

        return self._parse_x_search_response(query, normalized_sort, response, limit)

    # ------------------------------------------------------------------
    # HTTP & redirect handling
    # ------------------------------------------------------------------

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": (self.api_key or "").strip(),
            "Content-Type": "application/json",
            "User-Agent": "desearch-agno",
        }

    def _request_sync(
        self,
        method: Literal["GET", "POST"],
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> httpx.Response:
        current_method = method
        current_url = url
        current_params = params
        current_json = json_body
        headers = self._headers()
        origin = self._origin(url)

        for _ in range(MAX_REDIRECTS + 1):
            if current_method == "POST":
                response = httpx.post(
                    current_url,
                    json=current_json,
                    headers=headers,
                    timeout=self.timeout,
                    follow_redirects=False,
                )
            else:
                response = httpx.get(
                    current_url,
                    params=current_params,
                    headers=headers,
                    timeout=self.timeout,
                    follow_redirects=False,
                )

            if response.status_code not in REDIRECT_STATUS_CODES:
                return response

            next_url, next_method, next_params, next_json, headers = self._prepare_redirect(
                response, current_url, current_method, current_params, current_json, headers, origin
            )
            current_url, current_method, current_params, current_json = (
                next_url,
                next_method,
                next_params,
                next_json,
            )

        raise ValueError("Too many redirects while contacting the Desearch API.")

    async def _request_async(
        self,
        method: Literal["GET", "POST"],
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> httpx.Response:
        current_method = method
        current_url = url
        current_params = params
        current_json = json_body
        headers = self._headers()
        origin = self._origin(url)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for _ in range(MAX_REDIRECTS + 1):
                if current_method == "POST":
                    response = await client.post(
                        current_url,
                        json=current_json,
                        headers=headers,
                        follow_redirects=False,
                    )
                else:
                    response = await client.get(
                        current_url,
                        params=current_params,
                        headers=headers,
                        follow_redirects=False,
                    )

                if response.status_code not in REDIRECT_STATUS_CODES:
                    return response

                next_url, next_method, next_params, next_json, headers = await asyncio.to_thread(
                    self._prepare_redirect,
                    response,
                    current_url,
                    current_method,
                    current_params,
                    current_json,
                    headers,
                    origin,
                )
                current_url, current_method, current_params, current_json = (
                    next_url,
                    next_method,
                    next_params,
                    next_json,
                )

        raise ValueError("Too many redirects while contacting the Desearch API.")

    def _prepare_redirect(
        self,
        response: httpx.Response,
        current_url: str,
        current_method: Literal["GET", "POST"],
        current_params: Optional[Dict[str, Any]],
        current_json: Optional[Dict[str, Any]],
        headers: Dict[str, str],
        original_origin: str,
    ) -> Tuple[str, Literal["GET", "POST"], Optional[Dict[str, Any]], Optional[Dict[str, Any]], Dict[str, str]]:
        """Validate a 3xx redirect target before following it."""
        location = response.headers.get("location")
        if not location:
            raise ValueError(f"Redirect response ({response.status_code}) missing Location header.")

        next_url = urljoin(current_url, location)
        parsed = urlsplit(next_url)
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            raise ValueError(f"Refusing unsafe non-HTTPS redirect target: {next_url!r}")

        if target_err := self._validate_target_url(next_url):
            raise ValueError(target_err.removeprefix("Error: "))

        # Never forward the API key to a different origin on redirect.
        next_headers = dict(headers)
        if self._origin(next_url) != original_origin:
            next_headers.pop("Authorization", None)

        # 301/302/303 switch POST to GET per HTTP semantics; 307/308 preserve method & body.
        if response.status_code in (301, 302, 303) and current_method == "POST":
            return next_url, "GET", None, None, next_headers

        # Location on a 3xx already includes any query string; do not re-append params.
        return next_url, current_method, None, current_json, next_headers

    # ------------------------------------------------------------------
    # Validation & SSRF helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_base_url(base_url: str) -> str:
        parsed = urlsplit(base_url)
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            raise ValueError(f"Desearch base URL must be an https:// URL with a host, got {base_url!r}")
        return base_url

    def _resolved_base_url(self) -> str:
        return self._validate_base_url(self.base_url or DEFAULT_BASE_URL)

    @staticmethod
    def _origin(url: str) -> str:
        parsed = urlsplit(url)
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"

    def _api_key_error(self) -> Optional[str]:
        if not (self.api_key or "").strip():
            return "Error: DESEARCH_API_KEY is not set. Please set the DESEARCH_API_KEY environment variable or pass api_key."
        return None

    def _precheck_search(self, query: str, limit: int) -> Optional[str]:
        if err := self._api_key_error():
            return err
        if not query or not query.strip():
            return "Error: a non-empty search query is required."
        if limit < 0:
            return "Error: max_results cannot be negative."
        return None

    def _precheck_ai_search(
        self,
        query: str,
        limit: int,
        start_date: Optional[str],
        end_date: Optional[str],
    ) -> Optional[str]:
        if err := self._precheck_search(query, limit):
            return err
        parsed_start: Optional[datetime] = None
        parsed_end: Optional[datetime] = None
        if start_date is not None:
            try:
                parsed_start = datetime.strptime(start_date, "%Y-%m-%d")
            except ValueError:
                return f"Error: start_date must be in YYYY-MM-DD format, got {start_date!r}."
        if end_date is not None:
            try:
                parsed_end = datetime.strptime(end_date, "%Y-%m-%d")
            except ValueError:
                return f"Error: end_date must be in YYYY-MM-DD format, got {end_date!r}."
        if parsed_start and parsed_end and parsed_start > parsed_end:
            return "Error: start_date cannot be after end_date."
        return None

    def _precheck_x_search(self, query: str, sort: str, limit: int) -> Optional[str]:
        if err := self._precheck_search(query, limit):
            return err
        if sort.strip().lower() not in ("top", "latest"):
            return f"Error: sort must be 'Top' or 'Latest', got {sort!r}."
        return None

    @staticmethod
    def _validate_target_url(url: str) -> Optional[str]:
        """Validate that a target URL is a public HTTP(S) URL before sending it to Desearch.

        Refuses non-http(s) schemes, missing/malformed hosts, special-use internal suffixes,
        and any hostname resolving to a non-global (private, loopback, link-local, reserved,
        multicast, or unspecified) IP address.
        """
        if not url or not url.lower().startswith(("http://", "https://")):
            return f"Error: refusing to extract a non-http(s) URL: {url!r}"

        try:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").strip().lower().rstrip(".")
        except ValueError:
            host = ""

        if not host:
            return f"Error: refusing to extract a URL without a valid host: {url!r}"
        if host == "localhost" or host.endswith(INTERNAL_HOST_SUFFIXES):
            return f"Error: refusing to extract a private/internal host: {host!r}"

        addresses: List[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
                # Strip IPv6 zone index (e.g. "fe80::1%eth0") before parsing.
                addresses = [ipaddress.ip_address(str(info[4][0]).split("%")[0]) for info in infos]
            except (OSError, UnicodeError, ValueError) as e:
                return f"Error: could not resolve host {host!r}, so the URL was not sent for extraction: {e}"

        if not addresses or any(_is_internal_address(address) for address in addresses):
            return f"Error: refusing to extract a private/internal host: {host!r}"
        return None

    # ------------------------------------------------------------------
    # Request builders & response formatters
    # ------------------------------------------------------------------

    @staticmethod
    def _ai_search_payload(
        query: str,
        limit: int,
        start_date: Optional[str],
        end_date: Optional[str],
        include_summary: bool,
    ) -> Dict[str, Any]:
        # Desearch POST /search accepts count values of 10, 15, or 20 (min 10, max 20).
        if limit <= 10:
            count = 10
        elif limit <= 15:
            count = 15
        else:
            count = 20

        payload: Dict[str, Any] = {
            "query": query,
            "count": count,
            "highlights": True,
            "summary": include_summary,
        }
        if start_date is not None:
            payload["start_date"] = start_date
        if end_date is not None:
            payload["end_date"] = end_date
        return payload

    @staticmethod
    def _x_search_params(query: str, sort: str, limit: int) -> Dict[str, Any]:
        params: Dict[str, Any] = {"query": query, "sort": sort}
        if limit > 0:
            params["count"] = min(limit, 100)
        return params

    def _clean_text(self, text: Any) -> str:
        """Collapse excessive whitespace and truncate to ``max_snippet_chars``."""
        collapsed = " ".join(str(text or "").split())
        if 0 < self.max_snippet_chars < len(collapsed):
            return collapsed[: self.max_snippet_chars].rstrip() + "…"
        return collapsed

    def _sanitize(self, text: str) -> str:
        """Ensure the configured API key can never appear in logs or returned errors."""
        key = (self.api_key or "").strip()
        if key and key in text:
            return text.replace(key, "[REDACTED]")
        return text

    def _error_message(self, response: httpx.Response) -> Optional[str]:
        if response.is_success:
            return None

        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                raw_detail = body.get("detail") or body.get("message") or body.get("error") or ""
                if isinstance(raw_detail, list):
                    # FastAPI / HTTPValidationError returns a list of validation error dicts.
                    parts = [
                        str(item.get("msg") or item) if isinstance(item, dict) else str(item) for item in raw_detail
                    ]
                    detail = "; ".join(p for p in parts if p)
                else:
                    detail = str(raw_detail)
        except ValueError:
            detail = (response.text or "").strip()

        label = {
            401: "Desearch authentication failed (401)",
            402: "Desearch insufficient credits (402)",
            403: "Desearch access forbidden (403)",
            422: "Desearch validation error (422)",
            429: "Desearch rate limit exceeded (429)",
        }.get(response.status_code, f"Desearch API error ({response.status_code})")

        if response.status_code == 429:
            retry_after = response.headers.get("retry-after")
            if retry_after and not detail:
                detail = f"Retry after {retry_after}s"

        message = f"{label}: {detail}" if detail else label
        return self._sanitize(message)

    def _parse_web_search_response(self, query: str, response: httpx.Response, limit: int) -> str:
        if err := self._error_message(response):
            log_error(err)
            return err

        try:
            data = response.json()
        except ValueError:
            return "Error performing web search: the Desearch API returned a non-JSON response."

        raw_results = data.get("data") if isinstance(data, dict) else None
        if not isinstance(raw_results, list):
            return "Error performing web search: unexpected response from the Desearch API."

        results: List[Dict[str, Any]] = []
        for item in raw_results:
            if not isinstance(item, dict) or not item.get("link"):
                continue
            snippet_source = item.get("snippet") or " ".join(
                str(h) for h in (item.get("highlights") or []) if h is not None
            )
            results.append(
                {
                    "title": str(item.get("title") or item.get("link")),
                    "link": str(item["link"]),
                    "snippet": self._clean_text(snippet_source),
                }
            )
            if len(results) >= limit:
                break

        if not results:
            return "No results found."

        if self.format == "json":
            return json.dumps({"query": query, "results": results}, indent=2)

        lines = [f"# {query}", ""]
        for r in results:
            lines.append(f"### [{r['title']}]({r['link']})")
            if r["snippet"]:
                lines.append(r["snippet"])
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def _parse_ai_search_response(self, query: str, response: httpx.Response, limit: int) -> str:
        if err := self._error_message(response):
            log_error(err)
            return err

        try:
            data = response.json()
        except ValueError:
            return "Error performing AI search: the Desearch API returned a non-JSON response."

        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            return "Error performing AI search: unexpected response from the Desearch API."

        results: List[Dict[str, Any]] = []
        for item in data["results"]:
            if len(results) >= limit:
                break
            if not isinstance(item, dict) or not item.get("url"):
                continue
            raw_highlights = item.get("highlights")
            passages = (
                [self._clean_text(h) for h in raw_highlights if str(h or "").strip()]
                if isinstance(raw_highlights, list)
                else []
            )
            entry: Dict[str, Any] = {
                "title": str(item.get("title") or item.get("url")),
                "url": str(item["url"]),
                "passages": passages,
            }
            if item.get("published_date"):
                entry["published_date"] = str(item["published_date"])
            results.append(entry)

        summary_obj = data.get("summary")
        formatted_summary: Optional[Dict[str, Any]] = None
        if isinstance(summary_obj, dict) and summary_obj.get("text"):
            citations: List[Dict[str, Any]] = []
            raw_citations = summary_obj.get("citations")
            if isinstance(raw_citations, list):
                for c in raw_citations:
                    if isinstance(c, dict) and c.get("url"):
                        citations.append(
                            {
                                "index": c.get("index"),
                                "title": str(c.get("title") or c.get("url")),
                                "url": str(c["url"]),
                            }
                        )
            formatted_summary = {
                "text": str(summary_obj["text"]).strip(),
                "citations": citations,
            }

        if not results and formatted_summary is None:
            return "No results found."

        if self.format == "json":
            payload: Dict[str, Any] = {"query": query, "results": results}
            if formatted_summary is not None:
                payload["summary"] = formatted_summary
            return json.dumps(payload, indent=2)

        lines = [f"# {query}", ""]
        if formatted_summary is not None:
            lines.append("## Summary")
            lines.append(formatted_summary["text"])
            if formatted_summary["citations"]:
                lines.append("")
                lines.append("**Citations:**")
                for c in formatted_summary["citations"]:
                    idx = f"[{c['index']}] " if c.get("index") is not None else ""
                    lines.append(f"- {idx}[{c['title']}]({c['url']})")
            lines.append("")

        if results:
            lines.append("## Results")
            lines.append("")
            for r in results:
                lines.append(f"### [{r['title']}]({r['url']})")
                if r.get("published_date"):
                    lines.append(f"*Published: {r['published_date']}*")
                for passage in r["passages"]:
                    lines.append(f"> {passage}")
                lines.append("")

        return "\n".join(lines).rstrip() + "\n"

    def _parse_extract_response(self, url: str, response: httpx.Response) -> str:
        if err := self._error_message(response):
            log_error(err)
            return err

        content_type = response.headers.get("content-type", "").lower()
        content = ""
        if "application/json" in content_type:
            try:
                data = response.json()
                if isinstance(data, dict):
                    content = str(data.get("content") or data.get("markdown") or data.get("text") or "").strip()
            except ValueError:
                content = (response.text or "").strip()
        else:
            content = (response.text or "").strip()

        if not content:
            return f"No content could be extracted from {url}."
        return content

    def _parse_x_search_response(self, query: str, sort: str, response: httpx.Response, limit: int) -> str:
        if err := self._error_message(response):
            log_error(err)
            return err

        try:
            data = response.json()
        except ValueError:
            return "Error performing X search: the Desearch API returned a non-JSON response."

        raw_posts: Any = None
        if isinstance(data, list):
            raw_posts = data
        elif isinstance(data, dict):
            for key in ("data", "tweets", "results"):
                if key in data:
                    raw_posts = data[key]
                    break
        if not isinstance(raw_posts, list):
            return "Error performing X search: unexpected response from the Desearch API."

        posts: List[Dict[str, Any]] = []
        for item in raw_posts:
            if len(posts) >= limit:
                break
            if not isinstance(item, dict):
                continue
            text = self._clean_text(item.get("text"))
            if not text and not item.get("url") and not item.get("id"):
                continue

            raw_user = item.get("user")
            user: Dict[str, Any] = raw_user if isinstance(raw_user, dict) else {}
            username = str(user.get("username") or "").strip()
            display_name = str(user.get("name") or "").strip()
            if username and display_name:
                author = f"@{username} ({display_name})"
            elif username:
                author = f"@{username}"
            elif display_name:
                author = display_name
            else:
                author = "unknown"

            post_url = item.get("url")
            if not post_url and username and item.get("id"):
                post_url = f"https://x.com/{username}/status/{item['id']}"

            posts.append(
                {
                    "author": author,
                    "username": username or None,
                    "created_at": str(item.get("created_at") or ""),
                    "url": str(post_url) if post_url else "",
                    "text": text,
                    "like_count": int(item.get("like_count") or 0),
                    "retweet_count": int(item.get("retweet_count") or 0),
                    "reply_count": int(item.get("reply_count") or 0),
                    "quote_count": int(item.get("quote_count") or 0),
                    "view_count": item.get("view_count"),
                }
            )

        if not posts:
            return "No results found."

        if self.format == "json":
            return json.dumps({"query": query, "sort": sort, "results": posts}, indent=2)

        lines = [f"# X Search: {query}", ""]
        for p in posts:
            header = f"### {p['author']}"
            if p["created_at"]:
                header += f" — {p['created_at']}"
            lines.append(header)
            if p["text"]:
                lines.append(str(p["text"]))
            engagement = f"Likes: {p['like_count']} | Reposts: {p['retweet_count']} | Replies: {p['reply_count']}"
            if p["url"]:
                lines.append(f"{engagement} | [View post]({p['url']})")
            else:
                lines.append(engagement)
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


def _is_internal_address(address: Union[ipaddress.IPv4Address, ipaddress.IPv6Address]) -> bool:
    """Return True for any address that is not a public unicast address."""
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return (
        address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
        or not address.is_global
    )
