from __future__ import annotations

import asyncio
import json
import time
from os import getenv
from typing import Any
from urllib.parse import quote

import httpx

from agno.tools import Toolkit
from agno.utils.log import log_error

_RETRYABLE_STATUS_CODES = frozenset({429, 503})
_TERMINAL_JOB_STATUSES = frozenset({"done", "completed", "failed", "error"})


class FlatverifyTools(Toolkit):
    """Tools for verifying email addresses via the Flatverify REST API."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://app.flatverify.com/api/v1",
        timeout: float = 30.0,
        wait_timeout: float = 30.0,
        poll_interval: float = 1.0,
        max_retry_wait: float = 10.0,
        max_retries: int = 3,
        enable_verify_email: bool = True,
        enable_verify_emails: bool = True,
        enable_get_job: bool = True,
        enable_get_account: bool = True,
        all: bool = False,
        **kwargs: Any,
    ):
        """Initialize the Flatverify email verification toolkit.

        Args:
            api_key: Flatverify API key. Uses ``FLATVERIFY_API_KEY`` when omitted.
            base_url: Flatverify API base URL.
            timeout: Per-request HTTP timeout in seconds.
            wait_timeout: Maximum time in seconds to poll bulk verification jobs.
            poll_interval: Delay in seconds between bulk job status polls.
            max_retry_wait: Maximum wait in seconds honored from ``Retry-After`` headers.
            max_retries: Maximum number of retry attempts for HTTP 429 and 503 responses.
            enable_verify_email: Register the single-email verification tool.
            enable_verify_emails: Register the bulk email verification tool.
            enable_get_job: Register the job status retrieval tool.
            enable_get_account: Register the account details retrieval tool.
            all: Register all tools regardless of individual flags.
        """
        self._api_key = api_key or getenv("FLATVERIFY_API_KEY")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.wait_timeout = wait_timeout
        self.poll_interval = poll_interval
        self.max_retry_wait = max_retry_wait
        self.max_retries = max_retries

        if not self._api_key:
            log_error("FLATVERIFY_API_KEY not set. Please set the FLATVERIFY_API_KEY environment variable.")

        tools: list[Any] = []
        async_tools: list[tuple[Any, str]] = []
        if all or enable_verify_email:
            tools.append(self.verify_email)
            async_tools.append((self.averify_email, "verify_email"))
        if all or enable_verify_emails:
            tools.append(self.verify_emails)
            async_tools.append((self.averify_emails, "verify_emails"))
        if all or enable_get_job:
            tools.append(self.get_job)
            async_tools.append((self.aget_job, "get_job"))
        if all or enable_get_account:
            tools.append(self.get_account)
            async_tools.append((self.aget_account, "get_account"))

        name = kwargs.pop("name", "flatverify_tools")
        super().__init__(name=name, tools=tools, async_tools=async_tools, **kwargs)

    @property
    def api_key(self) -> str | None:
        """Return the configured Flatverify API key."""
        return self._api_key

    def __repr__(self) -> str:
        return f"FlatverifyTools(name={self.name!r}, base_url={self.base_url!r}, timeout={self.timeout!r})"

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise ValueError("Flatverify API key is required. Set FLATVERIFY_API_KEY or pass api_key.")
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _retry_delay(self, response: httpx.Response) -> float:
        raw_retry_after = response.headers.get("Retry-After")
        delay = 1.0
        if raw_retry_after is not None:
            try:
                delay = float(raw_retry_after)
            except ValueError:
                delay = 1.0
        return min(max(0.0, delay), max(0.0, self.max_retry_wait))

    @staticmethod
    def _json(payload: dict[str, Any]) -> str:
        return json.dumps(payload)

    @staticmethod
    def _http_error(response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json()
            detail = body.get("error", body.get("detail", body)) if isinstance(body, dict) else body
        except ValueError:
            detail = response.text
        return {
            "error": "Flatverify API request failed",
            "status_code": response.status_code,
            "detail": detail,
        }

    def _request(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            headers = self._headers()
        except ValueError as error:
            return {"error": str(error)}

        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout)) as client:
                for attempt in range(self.max_retries + 1):
                    response = client.request(method, url, headers=headers, json=json_body)
                    if response.status_code in _RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                        time.sleep(self._retry_delay(response))
                        continue
                    response.raise_for_status()
                    return response.json()
        except httpx.HTTPStatusError as error:
            return self._http_error(error.response)
        except httpx.RequestError as error:
            return {"error": "Flatverify API request failed", "detail": str(error)}
        except ValueError as error:
            return {"error": "Invalid JSON response from Flatverify API", "detail": str(error)}
        return {"error": "Flatverify API request failed"}

    async def _arequest(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            headers = self._headers()
        except ValueError as error:
            return {"error": str(error)}

        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout)) as client:
                for attempt in range(self.max_retries + 1):
                    response = await client.request(method, url, headers=headers, json=json_body)
                    if response.status_code in _RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                        await asyncio.sleep(self._retry_delay(response))
                        continue
                    response.raise_for_status()
                    return response.json()
        except httpx.HTTPStatusError as error:
            return self._http_error(error.response)
        except httpx.RequestError as error:
            return {"error": "Flatverify API request failed", "detail": str(error)}
        except ValueError as error:
            return {"error": "Invalid JSON response from Flatverify API", "detail": str(error)}
        return {"error": "Flatverify API request failed"}

    @staticmethod
    def _validate_single_email(email: str) -> str | None:
        if not isinstance(email, str) or not email.strip():
            return None
        return email.strip()

    @staticmethod
    def _validate_email_list(emails: list[str]) -> list[str] | None:
        if not isinstance(emails, list):
            return None
        cleaned = [item.strip() for item in emails if isinstance(item, str) and item.strip()]
        return cleaned if cleaned else None

    @staticmethod
    def _bulk_payload(emails: list[str], name: str | None) -> dict[str, Any]:
        payload: dict[str, Any] = {"emails": emails}
        if isinstance(name, str) and name.strip():
            payload["name"] = name.strip()
        return payload

    @staticmethod
    def _extract_job_id(payload: dict[str, Any]) -> str | None:
        job_id = payload.get("id") or payload.get("job_id")
        return str(job_id) if job_id else None

    @staticmethod
    def _is_terminal_job(payload: dict[str, Any]) -> bool:
        status = str(payload.get("status", "")).lower()
        return status in _TERMINAL_JOB_STATUSES

    def verify_email(self, email: str) -> str:
        """Verify a single email address in real time.

        Args:
            email: Email address to verify.

        Returns:
            JSON string with verification status, sub_status, and flags, or an error JSON string.
        """
        cleaned = self._validate_single_email(email)
        if cleaned is None:
            return self._json({"error": "email must be a non-empty string"})
        return self._json(self._request("POST", "/verify", json_body={"email": cleaned}))

    async def averify_email(self, email: str) -> str:
        """Asynchronously verify a single email address in real time.

        Args:
            email: Email address to verify.

        Returns:
            JSON string with verification status, sub_status, and flags, or an error JSON string.
        """
        cleaned = self._validate_single_email(email)
        if cleaned is None:
            return self._json({"error": "email must be a non-empty string"})
        return self._json(await self._arequest("POST", "/verify", json_body={"email": cleaned}))

    def verify_emails(self, emails: list[str], name: str | None = None) -> str:
        """Verify a list of email addresses as a bulk job and wait up to ``wait_timeout``.

        Args:
            emails: List of email addresses to verify.
            name: Optional name for the bulk verification job.

        Returns:
            JSON string with job results once finished, or the latest job status (including job ID) on timeout.
        """
        cleaned = self._validate_email_list(emails)
        if cleaned is None:
            return self._json({"error": "emails must be a non-empty list of email strings"})

        created = self._request("POST", "/verify/bulk", json_body=self._bulk_payload(cleaned, name))
        if "error" in created or self._is_terminal_job(created):
            return self._json(created)

        job_id = self._extract_job_id(created)
        if not job_id or self.wait_timeout <= 0:
            return self._json(created)

        deadline = time.monotonic() + self.wait_timeout
        latest = created
        encoded_id = quote(job_id, safe="")
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return self._json(latest)
            if self.poll_interval > 0:
                time.sleep(min(self.poll_interval, remaining))
            latest = self._request("GET", f"/jobs/{encoded_id}")
            if "error" in latest or self._is_terminal_job(latest):
                return self._json(latest)

    async def averify_emails(self, emails: list[str], name: str | None = None) -> str:
        """Asynchronously verify a list of email addresses as a bulk job and wait up to ``wait_timeout``.

        Args:
            emails: List of email addresses to verify.
            name: Optional name for the bulk verification job.

        Returns:
            JSON string with job results once finished, or the latest job status (including job ID) on timeout.
        """
        cleaned = self._validate_email_list(emails)
        if cleaned is None:
            return self._json({"error": "emails must be a non-empty list of email strings"})

        created = await self._arequest("POST", "/verify/bulk", json_body=self._bulk_payload(cleaned, name))
        if "error" in created or self._is_terminal_job(created):
            return self._json(created)

        job_id = self._extract_job_id(created)
        if not job_id or self.wait_timeout <= 0:
            return self._json(created)

        deadline = time.monotonic() + self.wait_timeout
        latest = created
        encoded_id = quote(job_id, safe="")
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return self._json(latest)
            if self.poll_interval > 0:
                await asyncio.sleep(min(self.poll_interval, remaining))
            latest = await self._arequest("GET", f"/jobs/{encoded_id}")
            if "error" in latest or self._is_terminal_job(latest):
                return self._json(latest)

    def get_job(self, job_id: str) -> str:
        """Retrieve the status and results of a Flatverify bulk verification job.

        Args:
            job_id: Identifier of the bulk verification job.

        Returns:
            JSON string with job status and verification rows, or an error JSON string.
        """
        if not isinstance(job_id, str) or not job_id.strip():
            return self._json({"error": "job_id must be a non-empty string"})
        encoded_id = quote(job_id.strip(), safe="")
        return self._json(self._request("GET", f"/jobs/{encoded_id}"))

    async def aget_job(self, job_id: str) -> str:
        """Asynchronously retrieve the status and results of a Flatverify bulk verification job.

        Args:
            job_id: Identifier of the bulk verification job.

        Returns:
            JSON string with job status and verification rows, or an error JSON string.
        """
        if not isinstance(job_id, str) or not job_id.strip():
            return self._json({"error": "job_id must be a non-empty string"})
        encoded_id = quote(job_id.strip(), safe="")
        return self._json(await self._arequest("GET", f"/jobs/{encoded_id}"))

    def get_account(self) -> str:
        """Retrieve current Flatverify account plan, rate limits, and remaining free checks.

        Returns:
            JSON string with account details, or an error JSON string.
        """
        return self._json(self._request("GET", "/account"))

    async def aget_account(self) -> str:
        """Asynchronously retrieve current Flatverify account plan, rate limits, and remaining free checks.

        Returns:
            JSON string with account details, or an error JSON string.
        """
        return self._json(await self._arequest("GET", "/account"))
