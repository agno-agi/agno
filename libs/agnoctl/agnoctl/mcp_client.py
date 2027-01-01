"""Minimal MCP streamable-HTTP client, used only to verify connections.

Speaks just enough JSON-RPC over streamable HTTP (initialize -> notifications/initialized
-> tools/list) to prove that a written client config would actually work. Implemented on
plain httpx so the CLI does not depend on the mcp package.
"""

import json
import time
from contextlib import ExitStack, suppress
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from agnoctl import __version__
from agnoctl.http import build_client

PROTOCOL_VERSION = "2025-03-26"

SESSION_HEADER = "mcp-session-id"


@dataclass
class MCPVerifyResult:
    ok: bool
    tools: List[str] = field(default_factory=list)
    status_code: Optional[int] = None
    error: Optional[str] = None
    # True when the endpoint answered with an OAuth challenge (401 + WWW-Authenticate):
    # for an OAuth-protected server that IS the healthy outcome -- the client completes
    # the sign-in itself -- so ok is True but no tools could be listed.
    oauth_challenge: bool = False

    def public_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "tools": len(self.tools),
            "status_code": self.status_code,
            "error": self.error,
            "oauth_challenge": self.oauth_challenge,
        }


def _parse_jsonrpc_body(
    response: httpx.Response, expected_id: Optional[int], remaining: Callable[[], float]
) -> Optional[Dict[str, Any]]:
    """Read through the matching reply. An SSE server can keep sending heartbeats after it."""
    if "text/event-stream" in response.headers.get("content-type", "").lower():
        data: List[str] = []
        for line in response.iter_lines():
            remaining()
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
            elif not line and data:
                payload = "\n".join(data)
                data.clear()
                try:
                    parsed = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict) and (expected_id is None or parsed.get("id") == expected_id):
                    return parsed
        return None

    body = bytearray()
    for chunk in response.iter_bytes():
        remaining()
        body.extend(chunk)
    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def verify_mcp(
    mcp_url: str,
    token: Optional[str] = None,
    timeout: float = 15.0,
    expect_oauth_challenge: bool = False,
    *,
    strict: bool = False,
) -> MCPVerifyResult:
    """Handshake with an MCP streamable-HTTP endpoint and list its tools.

    With ``expect_oauth_challenge``, a 401 that carries a WWW-Authenticate header is the
    healthy outcome (the endpoint is OAuth-protected and the client will run the sign-in
    flow itself); the CLI cannot list tools in that case. Never raises: connection
    problems and malformed payloads come back as a failed MCPVerifyResult so callers can
    report per-client outcomes.
    """
    try:
        return _verify_mcp(mcp_url, token, timeout, expect_oauth_challenge, strict)
    except Exception as e:  # never-raises contract
        return MCPVerifyResult(ok=False, error="MCP verification failed: " + (type(e).__name__ if strict else str(e)))


def _verify_mcp(
    mcp_url: str, token: Optional[str], timeout: float, expect_oauth_challenge: bool, strict: bool
) -> MCPVerifyResult:
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    if token:
        headers["Authorization"] = "Bearer " + token

    try:
        deadline = time.monotonic() + timeout

        def remaining() -> float:
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise httpx.TimeoutException("MCP handshake timed out")
            return seconds

        with build_client(timeout=timeout) as client, ExitStack() as cleanup:
            if strict:
                client.follow_redirects = False

            def close_session() -> None:
                # Some servers do not support DELETE. Cleanup must not change the verification result.
                with suppress(httpx.HTTPError):
                    with client.stream(
                        "DELETE", mcp_url, headers=headers, timeout=min(2.0, remaining()), follow_redirects=False
                    ):
                        pass

            def post(message: Dict[str, Any]) -> Tuple[httpx.Response, Optional[Dict[str, Any]]]:
                with client.stream("POST", mcp_url, headers=headers, timeout=remaining(), json=message) as response:
                    if message["method"] == "initialize" and response.is_success:
                        session_id = response.headers.get(SESSION_HEADER)
                        if session_id:
                            headers[SESSION_HEADER] = session_id
                            cleanup.callback(close_session)
                    remaining()
                    if not response.is_success or "id" not in message:
                        return response, None
                    return response, _parse_jsonrpc_body(response, message["id"] if strict else None, remaining)

            init_response, init_message = post(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {},
                        "clientInfo": {"name": "agnoctl", "version": __version__},
                    },
                },
            )
            remaining()
            if init_response.status_code in (401, 403):
                if expect_oauth_challenge:
                    if init_response.headers.get("www-authenticate") and (
                        not strict
                        or (
                            init_response.status_code == 401
                            and init_response.headers["www-authenticate"].lower().startswith("bearer ")
                        )
                    ):
                        return MCPVerifyResult(ok=True, status_code=init_response.status_code, oauth_challenge=True)
                    return MCPVerifyResult(
                        ok=False,
                        status_code=init_response.status_code,
                        error=(
                            "The MCP endpoint rejected the request without an OAuth challenge "
                            "(no WWW-Authenticate header); clients will not be able to sign in."
                        ),
                    )
                return MCPVerifyResult(
                    ok=False,
                    status_code=init_response.status_code,
                    error="The MCP endpoint rejected the credential (HTTP " + str(init_response.status_code) + ").",
                )
            if init_response.status_code >= 400:
                return MCPVerifyResult(
                    ok=False,
                    status_code=init_response.status_code,
                    error="MCP initialize failed with HTTP " + str(init_response.status_code) + ".",
                )
            if init_message is None or "result" not in init_message:
                return MCPVerifyResult(
                    ok=False,
                    status_code=init_response.status_code,
                    error="MCP initialize returned an unexpected payload.",
                )

            if strict and (
                not init_response.is_success
                or init_message.get("id") != 1
                or init_message.get("jsonrpc") != "2.0"
                or not isinstance(init_message["result"], dict)
                or "error" in init_message
                or not isinstance(init_message["result"].get("protocolVersion"), str)
                or not init_message["result"]["protocolVersion"].strip()
                or not isinstance(init_message["result"].get("capabilities"), dict)
                or not isinstance(init_message["result"].get("serverInfo"), dict)
                or any(
                    not isinstance(init_message["result"]["serverInfo"].get(k), str)
                    or not init_message["result"]["serverInfo"][k].strip()
                    for k in ("name", "version")
                )
            ):
                return MCPVerifyResult(ok=False, error="Invalid MCP initialize response.")
            if strict:
                headers["MCP-Protocol-Version"] = init_message["result"]["protocolVersion"]

            initialized, _ = post({"jsonrpc": "2.0", "method": "notifications/initialized"})
            if strict and not initialized.is_success:
                return MCPVerifyResult(
                    ok=False, status_code=initialized.status_code, error="MCP initialized notification failed."
                )
            tools_response, tools_message = post({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            if tools_response.status_code >= 400:
                return MCPVerifyResult(
                    ok=False,
                    status_code=tools_response.status_code,
                    error="MCP tools/list failed with HTTP " + str(tools_response.status_code) + ".",
                )
            if tools_message is None or "result" not in tools_message:
                return MCPVerifyResult(
                    ok=False,
                    status_code=tools_response.status_code,
                    error="MCP tools/list returned an unexpected payload.",
                )
            result = tools_message["result"]
            remaining()
            if strict and (
                not tools_response.is_success
                or "error" in tools_message
                or tools_message.get("id") != 2
                or tools_message.get("jsonrpc") != "2.0"
                or not isinstance(result, dict)
                or not isinstance(result.get("tools"), list)
                or any(
                    not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"]
                    for tool in result["tools"]
                )
            ):
                return MCPVerifyResult(ok=False, error="Invalid MCP tools/list response.")
            raw_tools = result.get("tools", []) if isinstance(result, dict) else []
            if not isinstance(raw_tools, list):
                raw_tools = []
            tools = [tool.get("name", "") for tool in raw_tools if isinstance(tool, dict)]
            return MCPVerifyResult(ok=True, tools=tools, status_code=tools_response.status_code)
    except httpx.HTTPError as e:
        return MCPVerifyResult(
            ok=False, error="Could not reach the MCP endpoint: " + (type(e).__name__ if strict else str(e))
        )
