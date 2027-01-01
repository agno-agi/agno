"""Verify a running platform without executing a tool or a run."""

import time
from pathlib import Path
from typing import Any, Dict, Optional

import typer

from agnoctl.commands._common import env_admin_credential, handle_cli_error, require_secure_url
from agnoctl.console import emit_json, print_info, print_success
from agnoctl.discovery import operation_target, remaining, wait_for_api
from agnoctl.errors import CLIError
from agnoctl.mcp_client import verify_mcp

CHECK_TIMEOUT = 90.0


def check_platform(payload: Dict[str, Any], json_mode: bool, compose_file: Optional[Path] = None) -> None:
    deadline = time.monotonic() + CHECK_TIMEOUT
    checks: Dict[str, Any] = {}
    payload["checks"] = checks
    try:
        url = operation_target(deadline, compose_file=compose_file)
        payload["target"] = url
        if not json_mode:
            print_info("Checking " + url)
        checks["api"] = {"ok": False, "url": url}
        info = wait_for_api(url, deadline)
        checks["api"]["ok"] = True
        if not json_mode:
            print_success("✓ AgentOS API   " + url)
        checks["mcp"] = {"enabled": info.mcp_enabled}
        if info.mcp_enabled:
            token = None if info.oauth_enabled else env_admin_credential()
            if token:
                require_secure_url(url, allow_http=False, offer_override=False)
            result = verify_mcp(
                info.mcp_url, token, timeout=remaining(deadline), expect_oauth_challenge=info.oauth_enabled, strict=True
            )
            checks["mcp"].update(url=info.mcp_url, **result.public_dict())
            if not result.ok:
                hint = None
                if result.status_code in (401, 403) and not info.oauth_enabled:
                    hint = "Export AGNO_ADMIN_TOKEN or OS_SECURITY_KEY with access to MCP."
                raise CLIError("MCP check failed. " + (result.error or "Check the MCP configuration."), hint=hint)
            detail = "Authentication required to list tools" if result.oauth_challenge else f"{len(result.tools)} tools"
            if not json_mode:
                print_success(f"✓ MCP server    {info.mcp_url}   {detail}")
    except CLIError as exc:
        exc.hint = ((exc.hint + " ") if exc.hint else "") + "Run agno check to retry."
        if not json_mode:
            raise handle_cli_error(exc, False)
        emit_json(dict(payload, error=exc.message, hint=exc.hint))
        raise typer.Exit(1)
    if json_mode:
        emit_json(payload)


def check(json_output: bool = typer.Option(False, "--json", help="Emit one JSON document.")) -> None:
    """Check the AgentOS API and list MCP tools when enabled."""
    check_platform({}, json_output)
