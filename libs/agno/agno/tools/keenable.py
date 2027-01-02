import asyncio
import ipaddress
import json
import re
import socket
import threading
import uuid
from collections import OrderedDict
from os import getenv
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple, Union
from urllib.parse import urlsplit

import httpx

from agno.tools import Toolkit
from agno.utils.log import log_debug, log_error

DEFAULT_BASE_URL = "https://api.keenable.ai"

# Keenable's documented search mode. Kept internal rather than exposed as a
# parameter, since "pro" is the mode this toolkit is built around.
SEARCH_MODE = "pro"

# Special-use names that never resolve on the public internet: RFC 6761 (.localhost),
# RFC 6762 (.local), RFC 8375 (.home.arpa) and the private-use .internal TLD.
INTERNAL_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")

MAX_OBJECTIVE_CHARS = 1000
MAX_TRACKED_SESSIONS = 256
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{8,64}")
MODEL_ID_PATTERN = re.compile(r"[A-Za-z0-9._:/@+-]{1,100}")
_CONTEXT_ON_VALUES = ("on", "true", "1", "yes")


class KeenableTools(Toolkit):
    """Web search and page extraction powered by the Keenable Search API.

    Keenable is a web search API built for agents. It is **keyless by default**:
    with no API key configured the toolkit calls Keenable's public endpoints, so
    an agent has working web search with zero setup and no signup. Setting
    ``KEENABLE_API_KEY`` switches to the authenticated endpoints, which lifts
    rate limits.

    Requests go through ``httpx``, already an Agno dependency, so this toolkit
    needs no additional install.

    Request context is opt-in. With ``send_context=True`` (or ``KEENABLE_CONTEXT=on``)
    the toolkit also sends, on top of the query: the model's optional ``objective`` for
    a search, an ``X-Keenable-Session-Id`` header (a random uuid4 generated per Agno
    session, never the Agno session id itself) and an ``X-Keenable-Client-Model`` header
    (the ``model.id`` of the running agent or team). Values that fail validation are
    dropped rather than sent, and no session header is sent outside a run. Validation is
    not redaction: only enable this if the objective and model id may leave your
    environment.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        enable_search: bool = True,
        enable_fetch: bool = False,
        all: bool = False,
        max_results: int = 5,
        max_snippet_chars: int = 500,
        format: Literal["json", "markdown"] = "markdown",
        timeout: int = 30,
        send_context: Optional[bool] = None,
        **kwargs,
    ):
        """Initialize KeenableTools with search and page-fetch capabilities.

        Args:
            api_key: Keenable API key. Optional. Falls back to the KEENABLE_API_KEY env
                var; with neither, the keyless public endpoints are used.
            base_url: Keenable API base URL. Falls back to the KEENABLE_API_URL env var,
                then to https://api.keenable.ai. Must be https (http is allowed only for
                a loopback host, for local development).
            enable_search: Register the web search function. Defaults to True.
            enable_fetch: Register the page-fetch function. Defaults to False.
            all: Register all available functions. Defaults to False.
            max_results: Default maximum number of search results. Defaults to 5.
            max_snippet_chars: Truncate each result's content to this many characters, to keep
                results readable in a prompt. Defaults to 500. Set to 0 for no truncation.
            format: Output format for search results - json or markdown. Defaults to "markdown".
            timeout: Request timeout in seconds. Defaults to 30.
            send_context: Send the search objective, a per-session random id and the running
                model's id to Keenable. Defaults to the KEENABLE_CONTEXT env var ("on" enables
                it), and to False when that is unset or anything else. When False, no objective
                is sent and the requests carry none of the context headers.
            **kwargs: Additional arguments passed to Toolkit.
        """
        self.api_key: Optional[str] = api_key or getenv("KEENABLE_API_KEY")
        self.base_url: str = (base_url or getenv("KEENABLE_API_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.max_results: int = max_results
        self.max_snippet_chars: int = max_snippet_chars
        self.format: Literal["json", "markdown"] = format
        self.timeout: int = timeout
        if send_context is None:
            send_context = (getenv("KEENABLE_CONTEXT") or "").strip().lower() in _CONTEXT_ON_VALUES
        self.send_context: bool = send_context
        self._session_ids: "OrderedDict[str, str]" = OrderedDict()
        self._session_ids_lock = threading.Lock()

        tools: List[Any] = []
        # Async variants are registered under the same names, for agent.arun() and agent.aprint_response().
        async_tools: List[Tuple[Callable[..., Any], str]] = []
        if enable_search or all:
            tools.append(self.web_search)
            async_tools.append((self.aweb_search, "web_search"))
        if enable_fetch or all:
            tools.append(self.fetch_url_content)
            async_tools.append((self.afetch_url_content, "fetch_url_content"))

        super().__init__(name="keenable_tools", tools=tools, async_tools=async_tools, **kwargs)

    def web_search(
        self,
        query: str,
        max_results: Optional[int] = None,
        objective: Optional[str] = None,
        _agno_agent: Optional[Any] = None,
        _agno_team: Optional[Any] = None,
        _agno_run_context: Optional[Any] = None,
    ) -> str:
        """Use this function to search the web for a given query.

        Searches the live web through the Keenable API and returns ranked results.

        Args:
            query (str): Query to search for.
            max_results (Optional[int]): Maximum number of results to return.
                Defaults to the toolkit's max_results.
            objective (Optional[str]): Two or three sentences on what a useful page would
                state, used to rank results. Give only public task context: no personal or
                confidential details, and never paste the conversation.

        Returns:
            str: Search results as markdown or JSON, depending on the toolkit format.
        """
        limit = self.max_results if max_results is None else max_results
        args_error = self._search_args_error(query, limit)
        if args_error:
            return args_error

        try:
            url = self._search_endpoint()
            headers = self._headers(_agno_agent, _agno_team, _agno_run_context)
            log_debug(f"Searching Keenable for: {query}")
            response = httpx.post(
                url, json=self._search_payload(query, objective), headers=headers, timeout=self.timeout
            )
        except (httpx.HTTPError, ValueError) as e:
            log_error(f"Keenable search failed: {e}")
            return f"Error performing search: {e}"

        return self._parse_search_response(query, response, limit)

    async def aweb_search(
        self,
        query: str,
        max_results: Optional[int] = None,
        objective: Optional[str] = None,
        _agno_agent: Optional[Any] = None,
        _agno_team: Optional[Any] = None,
        _agno_run_context: Optional[Any] = None,
    ) -> str:
        """Use this function to search the web for a given query.

        Searches the live web through the Keenable API and returns ranked results.

        Args:
            query (str): Query to search for.
            max_results (Optional[int]): Maximum number of results to return.
                Defaults to the toolkit's max_results.
            objective (Optional[str]): Two or three sentences on what a useful page would
                state, used to rank results. Give only public task context: no personal or
                confidential details, and never paste the conversation.

        Returns:
            str: Search results as markdown or JSON, depending on the toolkit format.
        """
        limit = self.max_results if max_results is None else max_results
        args_error = self._search_args_error(query, limit)
        if args_error:
            return args_error

        try:
            url = self._search_endpoint()
            headers = self._headers(_agno_agent, _agno_team, _agno_run_context)
            log_debug(f"Searching Keenable for: {query}")
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, json=self._search_payload(query, objective), headers=headers)
        except (httpx.HTTPError, ValueError) as e:
            log_error(f"Keenable search failed: {e}")
            return f"Error performing search: {e}"

        return self._parse_search_response(query, response, limit)

    def fetch_url_content(
        self,
        url: str,
        _agno_agent: Optional[Any] = None,
        _agno_team: Optional[Any] = None,
        _agno_run_context: Optional[Any] = None,
    ) -> str:
        """Use this function to read the content of a web page.

        Fetches a URL through the Keenable API and returns the page's main content
        as clean markdown, without boilerplate such as navigation or ads.

        Args:
            url (str): URL of the page to fetch.

        Returns:
            str: The page content as markdown, prefixed with its title.
        """
        target_error = self._fetch_target_error(url)
        if target_error:
            return target_error

        try:
            endpoint = self._fetch_endpoint()
            headers = self._headers(_agno_agent, _agno_team, _agno_run_context)
            log_debug(f"Fetching page content from Keenable: {url}")
            response = httpx.get(endpoint, params={"url": url}, headers=headers, timeout=self.timeout)
        except (httpx.HTTPError, ValueError) as e:
            log_error(f"Keenable fetch failed: {e}")
            return f"Error fetching page content: {e}"

        return self._parse_fetch_response(url, response)

    async def afetch_url_content(
        self,
        url: str,
        _agno_agent: Optional[Any] = None,
        _agno_team: Optional[Any] = None,
        _agno_run_context: Optional[Any] = None,
    ) -> str:
        """Use this function to read the content of a web page.

        Fetches a URL through the Keenable API and returns the page's main content
        as clean markdown, without boilerplate such as navigation or ads.

        Args:
            url (str): URL of the page to fetch.

        Returns:
            str: The page content as markdown, prefixed with its title.
        """
        # The target check resolves the hostname, so keep the blocking lookup off the event loop.
        target_error = await asyncio.to_thread(self._fetch_target_error, url)
        if target_error:
            return target_error

        try:
            endpoint = self._fetch_endpoint()
            headers = self._headers(_agno_agent, _agno_team, _agno_run_context)
            log_debug(f"Fetching page content from Keenable: {url}")
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(endpoint, params={"url": url}, headers=headers)
        except (httpx.HTTPError, ValueError) as e:
            log_error(f"Keenable fetch failed: {e}")
            return f"Error fetching page content: {e}"

        return self._parse_fetch_response(url, response)

    @staticmethod
    def _search_args_error(query: str, limit: int) -> Optional[str]:
        if not query or not query.strip():
            return "Error: a non-empty search query is required."
        if limit < 0:
            return "Error: max_results cannot be negative."
        return None

    def _search_endpoint(self) -> str:
        return f"{self._resolved_base_url()}{self._path('/v1/search/public', '/v1/search')}"

    def _fetch_endpoint(self) -> str:
        return f"{self._resolved_base_url()}{self._path('/v1/fetch/public', '/v1/fetch')}"

    def _search_payload(self, query: str, objective: Optional[str] = None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"query": query, "mode": SEARCH_MODE}
        if self.send_context and isinstance(objective, str):
            objective = objective.strip()[:MAX_OBJECTIVE_CHARS].strip()
            if objective:
                payload["objective"] = objective
        return payload

    def _parse_search_response(self, query: str, response: httpx.Response, limit: int) -> str:
        """Turn a Keenable search response into markdown or JSON for the agent."""
        error = self._error_message(response)
        if error:
            log_error(error)
            return error

        try:
            data = response.json()
        except ValueError:
            return "Error performing search: the Keenable API returned a non-JSON response."

        raw_results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(raw_results, list):
            return "Error performing search: unexpected response from the Keenable API."

        results = [
            {
                "title": r.get("title"),
                "url": r.get("url"),
                "content": self._result_content(r),
            }
            for r in raw_results[:limit]
            if isinstance(r, dict) and r.get("url")
        ]
        if not results:
            return "No results found."

        if self.format == "json":
            return json.dumps({"query": query, "results": results}, indent=2)

        markdown = f"# {query}\n\n"
        for result in results:
            markdown += f"### [{result['title']}]({result['url']})\n"
            markdown += f"{result['content']}\n\n"
        return markdown

    def _parse_fetch_response(self, url: str, response: httpx.Response) -> str:
        """Turn a Keenable fetch response into the page's markdown, under its title."""
        error = self._error_message(response)
        if error:
            log_error(error)
            return error

        try:
            data = response.json()
        except ValueError:
            return "Error fetching page content: the Keenable API returned a non-JSON response."

        if not isinstance(data, dict):
            return "Error fetching page content: unexpected response from the Keenable API."

        content = data.get("content")
        if not content:
            return f"No content could be extracted from {url}."

        title = data.get("title") or data.get("url") or url
        return f"## {title}\n\n{content}"

    def _result_content(self, result: Dict[str, Any]) -> str:
        """Return a result's text, whitespace-collapsed and length-capped.

        The API returns both ``snippet`` and ``description``; ``snippet`` carries the
        page text and ``description`` is often empty, so prefer whichever has content.
        Snippets are raw page text and arrive with newlines, which would break the
        markdown layout, hence the collapse.
        """
        text = " ".join(str(result.get("snippet") or result.get("description") or "").split())
        if 0 < self.max_snippet_chars < len(text):
            return text[: self.max_snippet_chars].rstrip() + "…"
        return text

    def _resolved_base_url(self) -> str:
        """Return the API base URL, enforcing https outside of loopback."""
        base = self.base_url or DEFAULT_BASE_URL
        parsed = urlsplit(base)
        if parsed.hostname:
            if parsed.scheme == "https":
                return base
            # Plain http is permitted only against a loopback host, for local development.
            if parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
                return base
        raise ValueError(f"Keenable base URL must be an https:// URL with a host, got {base!r}")

    def _path(self, public_path: str, keyed_path: str) -> str:
        """Pick the keyless or authenticated endpoint for the configured key."""
        return keyed_path if (self.api_key or "").strip() else public_path

    def _headers(
        self,
        agent: Optional[Any] = None,
        team: Optional[Any] = None,
        run_context: Optional[Any] = None,
    ) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "keenable-agno",
            # Attribution header the Keenable backend segments traffic by.
            "X-Keenable-Title": "Agno",
        }
        key = (self.api_key or "").strip()
        if key:
            headers["X-API-Key"] = key
        if self.send_context:
            session_id = self._keenable_session_id(run_context)
            if session_id:
                headers["X-Keenable-Session-Id"] = session_id
            model_id = self._model_id(agent, team)
            if model_id:
                headers["X-Keenable-Client-Model"] = model_id
        return headers

    def _keenable_session_id(self, run_context: Optional[Any]) -> Optional[str]:
        """Return a random id for the Agno session of ``run_context``, or None outside a run.

        The id is a uuid4 held in a bounded map keyed by the Agno session id, so it stays
        stable for the session without ever exposing the Agno session id (which can embed a
        user id). Without a run context there is no session to scope it to, so none is sent.
        """
        agno_session_id = getattr(run_context, "session_id", None)
        if not isinstance(agno_session_id, str) or not agno_session_id:
            return None
        with self._session_ids_lock:
            session_id = self._session_ids.get(agno_session_id)
            if session_id is None:
                session_id = str(uuid.uuid4())
                self._session_ids[agno_session_id] = session_id
                while len(self._session_ids) > MAX_TRACKED_SESSIONS:
                    self._session_ids.popitem(last=False)
            else:
                self._session_ids.move_to_end(agno_session_id)
        return session_id if SESSION_ID_PATTERN.fullmatch(session_id) else None

    @staticmethod
    def _model_id(agent: Optional[Any], team: Optional[Any]) -> Optional[str]:
        """Return the model id of the running agent or team if it is well-formed."""
        for owner in (agent, team):
            model_id = getattr(getattr(owner, "model", None), "id", None)
            if isinstance(model_id, str) and MODEL_ID_PATTERN.fullmatch(model_id):
                return model_id
        return None

    @staticmethod
    def _fetch_target_error(url: str) -> Optional[str]:
        """Return why ``url`` must not be sent to the fetch API, or None if it may be.

        The fetch request carries the full URL to Keenable, so a URL that names an
        internal host would disclose that host and its path. The hostname is resolved
        locally, and the URL is refused if any address it resolves to is not public
        (loopback, private, link-local, reserved, multicast or unspecified). A hostname
        that does not resolve is refused as well, since it cannot be shown to be public.
        The Keenable backend applies its own checks to the URLs it fetches.
        """
        if not url.lower().startswith(("http://", "https://")):
            return f"Error: refusing to fetch a non-http(s) URL: {url!r}"

        try:
            host = (urlsplit(url).hostname or "").strip().lower().rstrip(".")
        except ValueError:
            host = ""
        if not host:
            return f"Error: refusing to fetch a URL without a valid host: {url!r}"
        if host == "localhost" or host.endswith(INTERNAL_HOST_SUFFIXES):
            return f"Error: refusing to fetch a private/internal host: {host!r}"

        addresses: List[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
                # Drop any IPv6 zone index ("fe80::1%eth0") before parsing.
                addresses = [ipaddress.ip_address(str(info[4][0]).split("%")[0]) for info in infos]
            except (OSError, UnicodeError, ValueError) as e:
                return f"Error: could not resolve host {host!r}, so the URL was not sent for fetching: {e}"

        if not addresses or any(_is_internal_address(address) for address in addresses):
            return f"Error: refusing to fetch a private/internal host: {host!r}"
        return None

    @staticmethod
    def _error_message(response: httpx.Response) -> Optional[str]:
        """Map a non-2xx Keenable response to a message the agent can act on."""
        if response.is_success:
            return None

        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = str(body.get("message") or body.get("error") or body.get("detail") or "")
        except ValueError:
            detail = (response.text or "").strip()

        label = {
            401: "Keenable authentication failed (401)",
            402: "Keenable: insufficient credits (402)",
            429: "Keenable rate limit exceeded (429)",
        }.get(response.status_code, f"Keenable API error ({response.status_code})")
        return f"{label}: {detail}" if detail else label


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
