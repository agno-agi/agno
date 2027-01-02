"""Operate managed collections through the native API. No SDK or database dependency."""

import time
from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx
import typer

from agnoctl.commands._common import env_admin_credential, handle_cli_error, require_secure_url
from agnoctl.console import emit_json, print_info, print_success, print_warning
from agnoctl.discovery import operation_target, wait_for_api
from agnoctl.errors import CLIError
from agnoctl.http import _error_detail, build_client

knowledge_app = typer.Typer(help="Manage registered knowledge collections.", no_args_is_help=True)
WAIT_SECONDS = 2400.0
POLL_SECONDS = 2.0
MAX_POLL_RETRIES = 3


def _response(response: httpx.Response, expected: int) -> Dict[str, Any]:
    if response.status_code != expected:
        hint = (
            "Export AGNO_ADMIN_TOKEN or OS_SECURITY_KEY with the required permissions."
            if response.status_code in (401, 403)
            else None
        )
        raise CLIError("Knowledge refresh failed: " + _error_detail(response), hint=hint)
    data = response.json()
    if not isinstance(data, dict) or any(
        not isinstance(data.get(k), str) or not data[k].strip() for k in ("run_id", "knowledge_id", "status")
    ):
        raise CLIError("Invalid refresh response from AgentOS.")
    return data


def _wait(client: httpx.Client, receipt: Dict[str, Any], json_mode: bool) -> Dict[str, Any]:
    deadline = time.monotonic() + WAIT_SECONDS
    previous = ""
    retries = 0
    while time.monotonic() < deadline:
        # Only retry observation. A second POST could start another billable refresh.
        try:
            response = client.get(
                "/knowledge/refresh/" + quote(receipt["run_id"], safe=""),
                timeout=min(10, max(0.01, deadline - time.monotonic())),
            )
        except (httpx.NetworkError, httpx.TimeoutException, httpx.RemoteProtocolError):
            if retries >= MAX_POLL_RETRIES:
                raise
            response = None
        if response is None or (response.status_code in (408, 502, 503, 504) and retries < MAX_POLL_RETRIES):
            retries += 1
            time.sleep(min(POLL_SECONDS, max(0, deadline - time.monotonic())))
            continue
        retries = 0
        run = _response(response, 200)
        if run["run_id"] != receipt["run_id"] or run["knowledge_id"] != receipt["knowledge_id"]:
            raise CLIError("AgentOS returned a different refresh run.")
        status = run["status"]
        if status not in ("PENDING", "RUNNING"):
            return run
        progress = run.get("progress")
        line = status.capitalize()
        if isinstance(progress, dict):
            line = f"{progress.get('stage')}   {progress.get('processed', 0)}/{progress.get('discovered', 0)} pages"
        if not json_mode and line != previous:
            print_info(line)
            previous = line
        time.sleep(min(POLL_SECONDS, max(0, deadline - time.monotonic())))
    raise CLIError("Timed out waiting. The refresh was not cancelled.")


@knowledge_app.command("refresh")
def refresh(
    knowledge_id: Optional[str] = typer.Argument(
        None, help="AgentOS collection ID, required when several are available."
    ),
    force: bool = typer.Option(False, "--force", help="Allow a drop below half the published page count."),
    reindex: bool = typer.Option(False, "--reindex", help="Regenerate all embeddings. Additional costs may apply."),
    json_output: bool = typer.Option(False, "--json", help="Emit a single JSON document."),
) -> None:
    """Refresh the configured site and wait for publication."""
    payload: Dict[str, Any] = {}
    try:
        deadline = time.monotonic() + 30
        url = operation_target(deadline, write=True)
        payload["target"] = url
        require_secure_url(url, allow_http=False, what="a knowledge refresh", offer_override=False)
        if not json_output:
            print_info("Refreshing knowledge at " + url)
        wait_for_api(url, deadline)
        token = env_admin_credential()
        if reindex:
            print_warning("Reindexing every page may incur additional embedding costs.")
        with build_client(base_url=url, timeout=30) as client:
            client.follow_redirects = False
            if token:
                client.headers["Authorization"] = "Bearer " + token
            receipt = _response(
                client.post(
                    "/knowledge/refresh",
                    params={"knowledge_id": knowledge_id} if knowledge_id is not None else None,
                    json={"force": force, "reindex": reindex},
                ),
                202,
            )
            payload.update(receipt)
            if knowledge_id is not None and receipt["knowledge_id"] != knowledge_id:
                raise CLIError("AgentOS returned a different knowledge collection.")
            if not json_output:
                print_info("Collection   " + receipt["knowledge_id"])
                print_info("Run          " + receipt["run_id"])
            result = _wait(client, receipt, json_output)
            payload.update(result)
            report = result.get("report")
            if isinstance(report, dict) and not json_output:
                print_info(
                    "   ".join(
                        f"{report.get(k, 0)} {k}"
                        for k in ("new", "changed", "removed", "skipped", "failed", "uncertain")
                    )
                )
                for field in ("errors", "failed_paths"):
                    details = report.get(field)
                    if isinstance(details, list):
                        for detail in details:
                            print_warning(str(detail))
            if (
                result["status"] != "COMPLETED"
                or not isinstance(report, dict)
                or report.get("status") not in ("unchanged", "completed")
                or report.get("failed") != 0
                or report.get("uncertain") != 0
            ):
                detail = (
                    "Missing or incomplete refresh report."
                    if result["status"] == "COMPLETED"
                    else "Refresh ended with status " + result["status"] + "."
                )
                raise CLIError(str(result.get("error") or detail))
    except (CLIError, httpx.HTTPError, ValueError, KeyboardInterrupt) as exc:
        error = (
            exc
            if isinstance(exc, CLIError)
            else CLIError(
                "Stopped waiting. The refresh was not cancelled."
                if isinstance(exc, KeyboardInterrupt)
                else "Cannot read the refresh response. Check connectivity and server logs."
            )
        )
        if json_output:
            emit_json(dict(payload, error=error.full_message))
            raise typer.Exit(1)
        raise handle_cli_error(error, False)
    if json_output:
        emit_json(payload)
    else:
        print_success("Already up to date." if report["status"] == "unchanged" else "Refresh complete.")
