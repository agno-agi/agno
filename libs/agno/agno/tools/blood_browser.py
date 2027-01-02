import os
import shutil
import subprocess
from typing import Any, List, Optional
from urllib.parse import urlparse

import httpx

from agno.tools import Toolkit


def _validate_http_url(url: str) -> str:
    """Validate that url is a non-empty http(s) URL without whitespace."""
    if not url or not isinstance(url, str):
        raise ValueError("URL must be a non-empty string.")
    cleaned = url.strip()
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("URL must not contain whitespace.")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL must start with http:// or https:// and include a valid host.")
    return cleaned


class BloodBrowserTools(Toolkit):
    """Toolkit for rendering and extracting JavaScript pages with Blood Browser."""

    def __init__(
        self,
        blood_path: Optional[str] = None,
        server_url: Optional[str] = None,
        timeout: int = 30,
        enable_get_markdown: bool = True,
        enable_get_html: bool = True,
        enable_get_links: bool = True,
        enable_get_text: bool = False,
        enable_eval_js: bool = False,
        all: bool = False,
        **kwargs: Any,
    ):
        tools: List[Any] = []
        if all or enable_get_markdown:
            tools.append(self.get_markdown)
        if all or enable_get_html:
            tools.append(self.get_html)
        if all or enable_get_links:
            tools.append(self.get_links)
        if all or enable_get_text:
            tools.append(self.get_text)
        if all or enable_eval_js:
            tools.append(self.eval_js)

        super().__init__(name="blood_browser_tools", tools=tools, **kwargs)
        self.blood_path = blood_path
        self.server_url = server_url
        self.timeout = timeout

    def _resolve_executable(self) -> str:
        candidate = self.blood_path or os.getenv("BLOOD_BROWSER_PATH") or shutil.which("blood-browser")
        if candidate:
            return candidate
        raise RuntimeError(
            "Blood Browser executable not found. Install it from "
            "https://github.com/context-dot-dev/blood-browser, pass `blood_path=...`, "
            "set `BLOOD_BROWSER_PATH`, or pass `server_url=...`."
        )

    def _run_command(self, endpoint: str, url: str, extra_args: Optional[List[str]] = None, payload_extra: Optional[dict] = None) -> str:
        validated_url = _validate_http_url(url)

        if self.server_url:
            body = {"url": validated_url}
            if payload_extra:
                body.update(payload_extra)
            response = httpx.post(
                f"{self.server_url.rstrip('/')}/v1/{endpoint}",
                json=body,
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.text

        executable = self._resolve_executable()
        cmd = [executable, endpoint, validated_url]
        if extra_args:
            cmd.extend(extra_args)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=True,
        )
        return result.stdout

    def get_markdown(self, url: str) -> str:
        """Render a web page with Blood Browser and return clean Markdown."""
        return self._run_command("markdown", url)

    def get_html(self, url: str) -> str:
        """Render a web page with Blood Browser and return its post-JS HTML."""
        return self._run_command("html", url)

    def get_links(self, url: str) -> str:
        """Extract links from a web page rendered with Blood Browser."""
        return self._run_command("links", url)

    def get_text(self, url: str) -> str:
        """Extract visible text from a web page rendered with Blood Browser."""
        return self._run_command("text", url)

    def eval_js(self, url: str, script: str) -> str:
        """Evaluate JavaScript on a web page using Blood Browser and return the result."""
        if not script or not isinstance(script, str):
            raise ValueError("script must be a non-empty string.")
        return self._run_command("eval", url, extra_args=["--script", script], payload_extra={"script": script})
