import json
from os import getenv
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple, Union
from urllib.parse import urlsplit

import httpx

from agno.tools import Toolkit
from agno.utils.log import log_debug, log_error

SEARCH_URL = "https://api.search.tinyfish.ai"
FETCH_URL = "https://api.fetch.tinyfish.ai"

# TinyFish attributes traffic by this header.
CLIENT_NAME = "agno"

MAX_SEARCH_RESULTS = 10
MAX_FETCH_URLS = 10


class TinyFishTools(Toolkit):
    """Web search and page fetching powered by the TinyFish Search and Fetch APIs.

    ``web_search`` returns ranked results with title, URL, snippet and date.
    ``fetch_pages`` reads up to 10 URLs in one call and returns each page's main
    content as clean markdown; TinyFish renders the pages on its own servers.

    Requests go through ``httpx``, already an Agno dependency, so this toolkit
    needs no additional install. Create an API key at https://agent.tinyfish.ai/api-keys.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        enable_search: bool = True,
        enable_fetch: bool = True,
        all: bool = False,
        max_results: int = 5,
        max_snippet_chars: int = 500,
        location: Optional[str] = None,
        language: Optional[str] = None,
        include_domains: Optional[List[str]] = None,
        exclude_domains: Optional[List[str]] = None,
        format: Literal["json", "markdown"] = "markdown",
        timeout: int = 60,
        **kwargs,
    ):
        """Initialize TinyFishTools with search and page-fetch capabilities.

        Args:
            api_key: TinyFish API key. Falls back to the TINYFISH_API_KEY env var.
            enable_search: Register the web search function. Defaults to True.
            enable_fetch: Register the page-fetch function. Defaults to True.
            all: Register all available functions. Defaults to False.
            max_results: Default maximum number of search results, up to 10. Defaults to 5.
            max_snippet_chars: Truncate each search snippet to this many characters.
                Defaults to 500. Set to 0 for no truncation.
            location: Country code for localized results, such as "US". Defaults to None.
            language: Language code for results, such as "en". Defaults to None.
            include_domains: Only return search results from these domains. Defaults to None.
            exclude_domains: Leave out search results from these domains. Defaults to None.
            format: Output format - json or markdown. Defaults to "markdown".
            timeout: Request timeout in seconds. Defaults to 60.
            **kwargs: Additional arguments passed to Toolkit.
        """
        self.api_key: Optional[str] = api_key or getenv("TINYFISH_API_KEY")
        self.max_results: int = max_results
        self.max_snippet_chars: int = max_snippet_chars
        self.location: Optional[str] = location
        self.language: Optional[str] = language
        self.include_domains: Optional[List[str]] = include_domains
        self.exclude_domains: Optional[List[str]] = exclude_domains
        self.format: Literal["json", "markdown"] = format
        self.timeout: int = timeout

        tools: List[Any] = []
        # Async variants are registered under the same names, for agent.arun() and agent.aprint_response().
        async_tools: List[Tuple[Callable[..., Any], str]] = []
        if enable_search or all:
            tools.append(self.web_search)
            async_tools.append((self.aweb_search, "web_search"))
        if enable_fetch or all:
            tools.append(self.fetch_pages)
            async_tools.append((self.afetch_pages, "fetch_pages"))

        super().__init__(name="tinyfish_tools", tools=tools, async_tools=async_tools, **kwargs)

    def web_search(self, query: str, max_results: Optional[int] = None) -> str:
        """Use this function to search the web for a given query.

        Searches the live web through TinyFish and returns ranked results.

        Args:
            query (str): Query to search for.
            max_results (Optional[int]): Maximum number of results to return, up to 10.
                Defaults to the toolkit's max_results.

        Returns:
            str: Search results as markdown or JSON, depending on the toolkit format.
        """
        limit = self.max_results if max_results is None else max_results
        args_error = self._search_args_error(query, limit)
        if args_error:
            return args_error

        try:
            log_debug(f"Searching TinyFish for: {query}")
            response = httpx.get(
                SEARCH_URL, params=self._search_params(query), headers=self._headers(), timeout=self.timeout
            )
        except httpx.HTTPError as e:
            log_error(f"TinyFish search failed: {e}")
            return f"Error performing search: {e}"

        return self._parse_search_response(query, response, limit)

    async def aweb_search(self, query: str, max_results: Optional[int] = None) -> str:
        """Use this function to search the web for a given query.

        Searches the live web through TinyFish and returns ranked results.

        Args:
            query (str): Query to search for.
            max_results (Optional[int]): Maximum number of results to return, up to 10.
                Defaults to the toolkit's max_results.

        Returns:
            str: Search results as markdown or JSON, depending on the toolkit format.
        """
        limit = self.max_results if max_results is None else max_results
        args_error = self._search_args_error(query, limit)
        if args_error:
            return args_error

        try:
            log_debug(f"Searching TinyFish for: {query}")
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(SEARCH_URL, params=self._search_params(query), headers=self._headers())
        except httpx.HTTPError as e:
            log_error(f"TinyFish search failed: {e}")
            return f"Error performing search: {e}"

        return self._parse_search_response(query, response, limit)

    def fetch_pages(self, urls: List[str]) -> str:
        """Use this function to read the content of one or more web pages.

        Fetches up to 10 URLs through TinyFish and returns each page's main content
        as clean markdown, without boilerplate such as navigation or ads.

        Args:
            urls (List[str]): URLs of the pages to fetch, up to 10.

        Returns:
            str: Each page's content under its title, or an error for a page that could not be read.
        """
        cleaned, args_error = self._fetch_args(urls)
        if args_error:
            return args_error

        try:
            log_debug(f"Fetching {len(cleaned)} page(s) with TinyFish")
            response = httpx.post(
                FETCH_URL,
                json={"urls": cleaned, "format": "markdown"},
                headers=self._headers(),
                timeout=self._fetch_timeout(),
            )
        except httpx.HTTPError as e:
            log_error(f"TinyFish fetch failed: {e}")
            return f"Error fetching page content: {e}"

        return self._parse_fetch_response(response)

    async def afetch_pages(self, urls: List[str]) -> str:
        """Use this function to read the content of one or more web pages.

        Fetches up to 10 URLs through TinyFish and returns each page's main content
        as clean markdown, without boilerplate such as navigation or ads.

        Args:
            urls (List[str]): URLs of the pages to fetch, up to 10.

        Returns:
            str: Each page's content under its title, or an error for a page that could not be read.
        """
        cleaned, args_error = self._fetch_args(urls)
        if args_error:
            return args_error

        try:
            log_debug(f"Fetching {len(cleaned)} page(s) with TinyFish")
            async with httpx.AsyncClient(timeout=self._fetch_timeout()) as client:
                response = await client.post(
                    FETCH_URL, json={"urls": cleaned, "format": "markdown"}, headers=self._headers()
                )
        except httpx.HTTPError as e:
            log_error(f"TinyFish fetch failed: {e}")
            return f"Error fetching page content: {e}"

        return self._parse_fetch_response(response)

    def _search_args_error(self, query: str, limit: int) -> Optional[str]:
        if not query or not query.strip():
            return "Error: a non-empty search query is required."
        if limit < 0:
            return "Error: max_results cannot be negative."
        return self._missing_key_error()

    def _fetch_args(self, urls: Union[List[str], str]) -> Tuple[List[str], Optional[str]]:
        """Return the deduplicated URLs, or an error the agent can act on."""
        if isinstance(urls, str):
            urls = [urls]
        cleaned = list(dict.fromkeys(str(u).strip() for u in urls or [] if str(u).strip()))
        if not cleaned:
            return [], "Error: at least one http(s) URL is required."
        if len(cleaned) > MAX_FETCH_URLS:
            return [], f"Error: TinyFish fetches at most {MAX_FETCH_URLS} URLs per call; got {len(cleaned)}."
        for url in cleaned:
            try:
                parts = urlsplit(url)
                valid = parts.scheme in ("http", "https") and bool(parts.hostname)
            except ValueError:
                valid = False
            if not valid:
                return [], f"Error: not an absolute http(s) URL: {url!r}"
        return cleaned, self._missing_key_error()

    def _missing_key_error(self) -> Optional[str]:
        if (self.api_key or "").strip():
            return None
        return "Error: TINYFISH_API_KEY is not set. Create a key at https://agent.tinyfish.ai/api-keys"

    def _fetch_timeout(self) -> int:
        # Fetch renders every page before it answers, so it needs longer than search.
        return max(self.timeout, 150)

    def _search_params(self, query: str) -> Dict[str, str]:
        params = {
            "query": query,
            "location": (self.location or "").strip(),
            "language": (self.language or "").strip(),
            "include_domains": _join_domains(self.include_domains),
            "exclude_domains": _join_domains(self.exclude_domains),
        }
        return {key: value for key, value in params.items() if value}

    def _headers(self) -> Dict[str, str]:
        return {
            "Accept": "application/json",
            "X-API-Key": (self.api_key or "").strip(),
            "X-TF-Client-Name": CLIENT_NAME,
        }

    def _parse_search_response(self, query: str, response: httpx.Response, limit: int) -> str:
        """Turn a TinyFish search response into markdown or JSON for the agent."""
        error = _error_message(response)
        if error:
            log_error(error)
            return error

        try:
            data = response.json()
        except ValueError:
            return "Error performing search: the TinyFish API returned a non-JSON response."

        raw_results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(raw_results, list):
            return "Error performing search: unexpected response from the TinyFish API."

        results = [
            {
                "title": r.get("title") or "",
                "url": r.get("url"),
                "snippet": self._snippet(r.get("snippet")),
                "date": r.get("date"),
            }
            for r in raw_results
            if isinstance(r, dict) and r.get("url")
        ][: min(limit, MAX_SEARCH_RESULTS)]
        if not results:
            return "No results found."

        if self.format == "json":
            return json.dumps({"query": query, "results": results}, indent=2)

        markdown = f"# {query}\n\n"
        for result in results:
            markdown += f"### [{result['title'] or result['url']}]({result['url']})\n"
            if result["date"]:
                markdown += f"*{result['date']}*\n"
            markdown += f"{result['snippet']}\n\n"
        return markdown

    def _parse_fetch_response(self, response: httpx.Response) -> str:
        """Turn a TinyFish fetch response into one section per page."""
        error = _error_message(response)
        if error:
            log_error(error)
            return error

        try:
            data = response.json()
        except ValueError:
            return "Error fetching page content: the TinyFish API returned a non-JSON response."

        pages = data.get("results") if isinstance(data, dict) else None
        failures = (data.get("errors") or []) if isinstance(data, dict) else None
        if not isinstance(pages, list) or not isinstance(failures, list):
            return "Error fetching page content: unexpected response from the TinyFish API."

        read = [
            {"url": p.get("url"), "title": p.get("title") or p.get("url"), "content": p.get("text") or ""}
            for p in pages
            if isinstance(p, dict)
        ]
        # A URL TinyFish could not read is listed in ``errors``; the others still return.
        failed = [
            {"url": f.get("url"), "error": f.get("error") or "unknown error"} for f in failures if isinstance(f, dict)
        ]
        if not read and not failed:
            return "No content could be extracted."

        if self.format == "json":
            return json.dumps({"pages": read, "errors": failed}, indent=2)

        sections = [f"## {page['title']}\n\nSource: {page['url']}\n\n{page['content']}" for page in read]
        sections += [f"## {item['url']}\n\nError: could not read this page ({item['error']})." for item in failed]
        return "\n\n".join(sections)

    def _snippet(self, value: Any) -> str:
        """Collapse whitespace and cap the length, to keep results readable in a prompt."""
        text = " ".join(str(value or "").split())
        if 0 < self.max_snippet_chars < len(text):
            return text[: self.max_snippet_chars].rstrip() + "…"
        return text


def _join_domains(domains: Optional[List[str]]) -> str:
    """The Search API takes domain filters as one comma-separated string."""
    return ",".join(d.strip() for d in domains or [] if isinstance(d, str) and d.strip())


def _error_message(response: httpx.Response) -> Optional[str]:
    """Map a non-2xx TinyFish response to a message the agent can act on."""
    if response.is_success:
        return None

    detail = ""
    try:
        body = response.json()
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("code") or "")
            else:
                detail = str(error or body.get("message") or "")
    except ValueError:
        detail = (response.text or "").strip()[:300]

    label = {
        401: "TinyFish authentication failed (401)",
        403: "TinyFish request forbidden (403)",
        429: "TinyFish rate limit exceeded (429)",
    }.get(response.status_code, f"TinyFish API error ({response.status_code})")
    return f"{label}: {detail}" if detail else label
