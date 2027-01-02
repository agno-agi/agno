"""Verify a running platform without executing a tool or a run."""

import os
import shlex
import time
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, Optional

import typer

from agnoctl.commands._common import env_admin_credential, handle_cli_error, require_secure_url
from agnoctl.console import emit_json, print_info, print_success
from agnoctl.discovery import URL_ENV_VAR, find_compose_file, operation_target, remaining, wait_for_api
from agnoctl.errors import CLIError
from agnoctl.mcp_client import verify_mcp

CHECK_TIMEOUT = 90.0

CredentialsOption = typer.Option(
    False, "--use-env-credentials", help="Allow MCP verification to use shell credentials when AGENTOS_URL matches."
)


def check_platform(
    payload: Dict[str, Any], json_mode: bool, compose_file: Optional[Path] = None, *, use_env_credentials: bool = False
) -> None:
    deadline = time.monotonic() + CHECK_TIMEOUT
    checks: Dict[str, Any] = {}
    payload["checks"] = checks
    retry_with_credentials = use_env_credentials
    try:
        url = operation_target(deadline, compose_file=compose_file)
        payload["target"] = url
        if not json_mode:
            print_info("Checking " + url)
        checks["api"] = {"ok": False, "url": url}
        info = wait_for_api(url, deadline, allow_public=True)
        checks["api"]["ok"] = True
        if not json_mode:
            print_success("OK AgentOS API   " + url)
        checks["mcp"] = {"enabled": info.mcp_enabled}
        if info.mcp_enabled:
            result = verify_mcp(
                info.mcp_url, timeout=remaining(deadline), expect_oauth_challenge=info.oauth_enabled, strict=True
            )
            hint = None
            if result.status_code in (401, 403) and not info.oauth_enabled:
                # A different local project can reuse an exported URL.
                retry_with_credentials = True
                token = env_admin_credential()
                matches = os.environ.get(URL_ENV_VAR, "").rstrip("/") == url
                if use_env_credentials and token and matches:
                    require_secure_url(url, allow_http=False, offer_override=False)
                    result = verify_mcp(info.mcp_url, token, timeout=remaining(deadline), strict=True)
                    if result.status_code in (401, 403):
                        hint = "Check that the exported credential has access to MCP."
                else:
                    result.error = "MCP requires authentication. No credential was sent."
                    hint = "Only retry with credentials if you trust this server."
                    if not token or not matches:
                        hint = (
                            f"Export AGENTOS_URL={shlex.quote(url)} and a matching AGNO_ADMIN_TOKEN or OS_SECURITY_KEY. "
                            + hint
                        )
            checks["mcp"].update(url=info.mcp_url, **result.public_dict())
            if not result.ok:
                raise CLIError("MCP check failed. " + (result.error or "Check the MCP configuration."), hint=hint)
            detail = "Authentication required to list tools" if result.oauth_challenge else f"{len(result.tools)} tools"
            if not json_mode:
                print_success(f"OK MCP server    {info.mcp_url}   {detail}")
    except CLIError as exc:
        retry = "agno check"
        if compose_file is not None:
            path = f'"{compose_file}"' if isinstance(compose_file, PureWindowsPath) else shlex.quote(str(compose_file))
            retry += " --file " + path
        if retry_with_credentials:
            retry += " --use-env-credentials"
        exc.hint = ((exc.hint + " ") if exc.hint else "") + f"Run {retry} to retry."
        if not json_mode:
            raise handle_cli_error(exc, False)
        emit_json(dict(payload, error=exc.message, hint=exc.hint))
        raise typer.Exit(1)
    if json_mode:
        emit_json(payload)


def check(
    file: Optional[str] = typer.Option(
        None, "--file", "-f", help="Check this Compose project even if AGENTOS_URL is set."
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit one JSON document."),
    use_env_credentials: bool = CredentialsOption,
) -> None:
    """Check the AgentOS API and list MCP tools when enabled."""
    try:
        compose_file = find_compose_file(file) if file is not None else None
    except CLIError as exc:
        raise handle_cli_error(exc, json_output)
    check_platform({}, json_output, compose_file, use_env_credentials=use_env_credentials)
