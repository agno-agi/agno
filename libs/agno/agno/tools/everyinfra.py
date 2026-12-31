import json
import time
import urllib.parse
import uuid
from os import getenv
from typing import Any, Dict, List, Optional

from agno.tools import Toolkit
from agno.utils.log import log_error

try:
    import requests
except ImportError:
    raise ImportError("`requests` not installed. Please install using `pip install requests`")

DEFAULT_BASE_URL = "https://api.everyinfra.com"
USER_AGENT = "agno-everyinfra-tools/0.1.0"
RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
RETRY_DELAYS_SECS = (2.0, 5.0, 12.0)
TERMINAL_JOB_STATUSES = {
    "succeeded",
    "completed",
    "failed",
    "cancelled",
    "canceled",
    "expired",
    "refunded",
}

SEARCH_URL_TOOLS = {"read", "map", "crawl", "lens", "similar"}
SEARCH_TARGET_TOOLS = {"harvest"}

TRANSCRIPT_PLATFORM_ACTIONS: Dict[str, str] = {
    "youtube": "transcript",
    "tiktok": "transcript",
    "douyin": "transcript",
    "bilibili": "subtitles",
    "twitter": "video_transcript",
    "reddit": "post_transcript",
    "facebook": "post_transcript",
    "linkedin": "transcript",
    "youku": "transcript",
}


class EveryInfraTools(Toolkit):
    """
    EveryInfra toolkit for Agno agents: 184 structured public-data platforms (1,903 APIs),
    17 live web search & Markdown crawl tools, and 9 platform-native video transcript endpoints
    behind one API key.

    Args:
        api_key (Optional[str]): EveryInfra API key. Falls back to EVERYINFRA_API_KEY env var.
        base_url (str): Gateway base URL. Defaults to https://api.everyinfra.com.
        enable_web_search (bool): Enable live web search across 17 search tools. Default True.
        enable_read_webpage (bool): Enable clean Markdown extraction, site mapping & crawling. Default True.
        enable_fetch_platform_data (bool): Enable structured data extraction across 184 platforms. Default True.
        enable_video_transcript (bool): Enable per-platform video transcript extraction across 9 platforms. Default True.
        enable_list_platforms (bool): Enable live catalog inspection. Default True.
        all (bool): Enable all tools regardless of individual flags. Default False.
        timeout (int): HTTP request timeout in seconds. Default 60.
        poll_interval (float): Seconds between async job polls. Default 3.0.
        async_timeout (float): Max seconds to wait for async jobs. Default 240.0.
        enable_retry (bool): Retry transient 429/502/503/504 errors with exponential backoff. Default True.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
        enable_web_search: bool = True,
        enable_read_webpage: bool = True,
        enable_fetch_platform_data: bool = True,
        enable_video_transcript: bool = True,
        enable_list_platforms: bool = True,
        all: bool = False,
        timeout: int = 60,
        poll_interval: float = 3.0,
        async_timeout: float = 240.0,
        enable_retry: bool = True,
        **kwargs,
    ):
        self.api_key = api_key or getenv("EVERYINFRA_API_KEY")
        if not self.api_key:
            log_error("EVERYINFRA_API_KEY not provided")
            raise ValueError(
                "No EveryInfra API key provided. Pass api_key or set EVERYINFRA_API_KEY "
                "(create one at https://everyinfra.com/en/docs?ref=d1-agno-b1)."
            )

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.async_timeout = async_timeout
        self.enable_retry = enable_retry

        tools: List[Any] = []
        if all or enable_web_search:
            tools.append(self.web_search)
        if all or enable_read_webpage:
            tools.append(self.read_webpage)
        if all or enable_fetch_platform_data:
            tools.append(self.fetch_platform_data)
        if all or enable_video_transcript:
            tools.append(self.extract_video_transcript)
        if all or enable_list_platforms:
            tools.append(self.list_platforms)

        super().__init__(name="everyinfra_tools", tools=tools, **kwargs)

    def _headers(self, idempotency_key: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]] = None,
        qs: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        max_attempts = (len(RETRY_DELAYS_SECS) + 1) if self.enable_retry else 1
        last_err: Optional[Exception] = None

        for attempt in range(max_attempts):
            try:
                resp = requests.request(
                    method=method,
                    url=url,
                    json=body,
                    params=qs,
                    headers=self._headers(idempotency_key),
                    timeout=self.timeout,
                )
                if resp.status_code in RETRYABLE_STATUS_CODES and attempt < max_attempts - 1:
                    time.sleep(RETRY_DELAYS_SECS[attempt])
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"EveryInfra HTTP {resp.status_code} on {path}: {resp.text[:400]}"
                    )
                return resp.json() if resp.text.strip() else {}
            except requests.RequestException as exc:
                last_err = exc
                if attempt < max_attempts - 1:
                    time.sleep(RETRY_DELAYS_SECS[attempt])
                    continue
                raise RuntimeError(f"EveryInfra network error on {path}: {exc}") from exc

        raise RuntimeError(f"EveryInfra request failed on {path}: {last_err}")

    def _maybe_poll(self, resp: Dict[str, Any]) -> Dict[str, Any]:
        job_id = resp.get("job_id")
        if not isinstance(job_id, str) and isinstance(resp.get("data"), dict):
            job_id = resp["data"].get("job_id")
        status = str(
            resp.get("status")
            or (resp.get("data", {}).get("status") if isinstance(resp.get("data"), dict) else "")
        ).lower()
        if not isinstance(job_id, str) or not job_id or status in TERMINAL_JOB_STATUSES:
            return resp

        deadline = time.monotonic() + max(10.0, self.async_timeout)
        encoded = urllib.parse.quote(job_id, safe="")
        while time.monotonic() < deadline:
            time.sleep(max(0.2, self.poll_interval))
            poll = self._request("GET", f"/api/v1/jobs/{encoded}")
            pstatus = str(
                poll.get("status")
                or (poll.get("data", {}).get("status") if isinstance(poll.get("data"), dict) else "")
            ).lower()
            if pstatus in TERMINAL_JOB_STATUSES:
                return poll

        raise RuntimeError(f"EveryInfra async job '{job_id}' timed out after {self.async_timeout}s")

    def web_search(
        self,
        q: str,
        tool: str = "web",
        num: Optional[int] = 10,
    ) -> str:
        """Use when you need live web, news, forum, scholar, shopping, places, semantic, or crosscheck search results.

        Args:
            q (str): Search query string (or target URL when tool is read/map/crawl/lens/similar).
            tool (str): One of 17 EveryInfra search tools (web, deep, news, forum, scholar, shopping, places, semantic, crosscheck, etc.).
            num (Optional[int]): Maximum number of results to return.

        Returns:
            str: JSON string containing structured search results with source URLs.
        """
        selected = tool.strip().lower()
        if selected in SEARCH_URL_TOOLS:
            params: Dict[str, Any] = {"url": q}
        elif selected in SEARCH_TARGET_TOOLS:
            params = {"target": q}
        else:
            params = {"q": q}
        if num is not None:
            params["num"] = num

        res = self._request(
            "POST",
            "/api/v1/search",
            body={"tool": selected, "params": params},
            idempotency_key=f"agno-{uuid.uuid4().hex[:16]}",
        )
        return json.dumps(self._maybe_poll(res), ensure_ascii=False)

    def read_webpage(
        self,
        url: str,
        mode: str = "read",
        num: Optional[int] = None,
        instructions: Optional[str] = None,
    ) -> str:
        """Use when you need clean Markdown from a webpage URL, a site URL map, or a multi-page docs crawl.

        Args:
            url (str): Target webpage or site root URL.
            mode (str): Extraction mode: 'read' (clean Markdown), 'map' (site URLs), or 'crawl' (multi-page crawl).
            num (Optional[int]): Optional max URLs/pages for 'map' or 'crawl'.
            instructions (Optional[str]): Optional natural-language filter for 'crawl'.

        Returns:
            str: JSON string containing extracted Markdown/text or URL list.
        """
        m = mode.strip().lower()
        if m == "scrape":
            m = "read"
        if m not in {"read", "map", "crawl"}:
            raise ValueError(f"Unsupported mode '{mode}'. Use 'read', 'map', or 'crawl'.")

        params: Dict[str, Any] = {"url": url.strip()}
        if num is not None and m in {"map", "crawl"}:
            params["num"] = num
        if instructions and m == "crawl":
            params["instructions"] = instructions

        res = self._request(
            "POST",
            "/api/v1/search",
            body={"tool": m, "params": params},
            idempotency_key=f"agno-{uuid.uuid4().hex[:16]}",
        )
        return json.dumps(self._maybe_poll(res), ensure_ascii=False)

    def fetch_platform_data(
        self,
        platform: str,
        action: str,
        keyword: Optional[str] = None,
        url: Optional[str] = None,
        username: Optional[str] = None,
        product_id: Optional[str] = None,
        limit: Optional[int] = None,
        params: Optional[Dict[str, Any]] = None,
        mode: Optional[str] = None,
    ) -> str:
        """Use when you need structured public posts, profiles, comments, products, reviews, or AI citations from 184 platforms (1,903 APIs).

        Args:
            platform (str): Platform ID (e.g. tiktok, youtube, xiaohongshu, douyin, instagram, amazon, shopee, reddit, twitter, linkedin, google_maps_reviews).
            action (str): Action ID on that platform (e.g. search, profile, comments, reviews, shop_search, business_listings).
            keyword (Optional[str]): Top-level search keyword (merged into params['keyword']).
            url (Optional[str]): Top-level post, video, or product URL (merged into params['url']).
            username (Optional[str]): Top-level public handle without @ (merged into params['username']).
            product_id (Optional[str]): Top-level product ID (merged into params['product_id']).
            limit (Optional[int]): Optional max items to return.
            params (Optional[Dict[str, Any]]): Optional extra platform-specific parameters.
            mode (Optional[str]): Optional 'sync' or 'async'. Async jobs are polled automatically.

        Returns:
            str: JSON string containing structured platform records.
        """
        merged: Dict[str, Any] = dict(params or {})
        for key, val in (
            ("keyword", keyword),
            ("url", url),
            ("username", username),
            ("product_id", product_id),
            ("limit", limit),
        ):
            if val is not None and key not in merged:
                merged[key] = val

        body: Dict[str, Any] = {
            "platform": platform.strip().lower(),
            "action": action.strip(),
            "params": merged,
        }
        if mode:
            body["mode"] = mode

        res = self._request(
            "POST",
            "/api/v1/social",
            body=body,
            idempotency_key=f"agno-{uuid.uuid4().hex[:16]}",
        )
        return json.dumps(self._maybe_poll(res), ensure_ascii=False)

    def extract_video_transcript(
        self,
        platform: str,
        url: str,
    ) -> str:
        """Use when you need platform-native video transcripts or subtitles from a public URL across 9 supported platforms.

        Args:
            platform (str): Video platform: youtube, tiktok, douyin, bilibili, twitter, reddit, facebook, linkedin, or youku.
            url (str): Full public video or post URL.

        Returns:
            str: JSON string containing the extracted transcript or subtitles.
        """
        plat = platform.strip().lower()
        if plat not in TRANSCRIPT_PLATFORM_ACTIONS:
            supported = ", ".join(sorted(TRANSCRIPT_PLATFORM_ACTIONS))
            raise ValueError(f"Unsupported transcript platform '{platform}'. Supported: {supported}")

        return self.fetch_platform_data(
            platform=plat,
            action=TRANSCRIPT_PLATFORM_ACTIONS[plat],
            url=url,
        )

    def list_platforms(
        self,
        platform: Optional[str] = None,
    ) -> str:
        """Use when you need to discover available EveryInfra platforms, actions, required parameters, and per-call USD prices.

        Args:
            platform (Optional[str]): Optional platform ID to inspect its actions and schemas; omit to list all 184 platforms.

        Returns:
            str: JSON string containing the compact platform list or detailed platform capability schemas.
        """
        qs: Dict[str, Any] = {"platform": platform.strip().lower()} if platform else {"compact": 1}
        res = self._request("GET", "/api/v1/social/catalog", qs=qs)
        return json.dumps(res, ensure_ascii=False)
