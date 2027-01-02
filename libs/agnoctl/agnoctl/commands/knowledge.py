"""Operate managed collections through the native API. No SDK or database dependency."""

import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import quote

import httpx
import typer

from agnoctl.commands._common import env_admin_credential, handle_cli_error, require_secure_url
from agnoctl.console import emit_json, print_heading, print_info, print_success, print_warning
from agnoctl.discovery import operation_target, wait_for_api
from agnoctl.errors import CLIError
from agnoctl.http import _error_detail, build_client

knowledge_app = typer.Typer(help="Manage registered knowledge collections.", no_args_is_help=True)
WAIT_SECONDS = 2400.0
POLL_SECONDS = 2.0
MAX_POLL_RETRIES = 3


def _data(response: httpx.Response, expected: int = 200) -> Any:
    if response.status_code != expected:
        hint = (
            "Export AGNO_ADMIN_TOKEN or OS_SECURITY_KEY with the required permissions."
            if response.status_code in (401, 403)
            else None
        )
        raise CLIError("Knowledge request failed: " + _error_detail(response), hint=hint)
    return response.json()


def _response(response: httpx.Response, expected: int) -> Dict[str, Any]:
    data = _data(response, expected)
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


@contextmanager
def _connection(payload: Dict[str, Any], json_output: bool) -> Iterator[httpx.Client]:
    try:
        deadline = time.monotonic() + 30
        url = operation_target(deadline, write=True)
        payload["target"] = url
        require_secure_url(url, allow_http=False, what="a knowledge request", offer_override=False)
        wait_for_api(url, deadline)
        token = env_admin_credential()
        with build_client(base_url=url, timeout=30) as client:
            client.follow_redirects = False
            if token:
                client.headers["Authorization"] = "Bearer " + token
            yield client
    except (CLIError, httpx.HTTPError, ValueError, KeyError, TypeError, KeyboardInterrupt) as exc:
        error = (
            exc
            if isinstance(exc, CLIError)
            else CLIError(
                "Interrupted. Any submitted refresh was not cancelled."
                if isinstance(exc, KeyboardInterrupt)
                else "Cannot read the knowledge response. Check connectivity and server logs."
            )
        )
        if json_output:
            emit_json(dict(payload, error=error.full_message))
            raise typer.Exit(1)
        raise handle_cli_error(error, False)


def _collections(client: httpx.Client, knowledge_id: Optional[str]) -> List[Dict[str, Any]]:
    data = _data(
        client.get("/knowledge/status", params={"knowledge_id": knowledge_id} if knowledge_id is not None else None)
    )
    if not isinstance(data, list) or any(
        not isinstance(item, dict)
        or not item.get("knowledge_id")
        or "page_count" not in item
        or (item["page_count"] is None and not item.get("error"))
        or (item["page_count"] is not None and (type(item["page_count"]) is not int or item["page_count"] < 0))
        for item in data
    ):
        raise CLIError("Invalid knowledge status from AgentOS.")
    if knowledge_id is not None and [item["knowledge_id"] for item in data] != [knowledge_id]:
        raise CLIError("AgentOS returned a different knowledge collection.")
    return data


def _run_summary(run: Optional[Dict[str, Any]]) -> str:
    if not run:
        return "None recorded"
    stamp = datetime.fromtimestamp(run.get("updated_at") or run["created_at"], tz=timezone.utc)
    result = (run.get("report") or {}).get("status") or run["status"]
    return f"{stamp:%Y-%m-%d %H:%M:%S UTC}   {result}"


def _print_collection(item: Dict[str, Any]) -> None:
    print_heading(f"{item['name']} ({item['knowledge_id']})")
    print_info(f"Source          {item['source'] or 'Local development source'}")
    count = item["page_count"]
    print_info("Published       " + ("Unavailable" if count is None else f"{count:,} pages"))
    attempt = item.get("last_attempt")
    if item.get("history_available", True):
        print_info("Last success    " + _run_summary(item.get("last_success")))
        print_info("Last attempt    " + _run_summary(attempt))
    else:
        print_info("History         Unavailable")
    if attempt and attempt.get("error"):
        print_info("Error           " + attempt["error"])
    report = (attempt or {}).get("report")
    if report:
        print_info(f"Last report     {report['failed']} failed, {report['uncertain']} uncertain")
        for error in dict.fromkeys(report.get("errors", [])):
            print_info("                " + error.replace("_", " "))
        for path in report.get("failed_paths", []):
            print_info("                " + path)
    for run in item["active"]:
        progress = run.get("progress")
        print_info(f"Active          {run['status']}   {run['run_id']}")
        if progress:
            print_info(
                f"                {progress['stage']}   {progress['processed']}/{progress['discovered']} pages"
                f"   {progress.get('failed', 0)} failed, {progress.get('unknown', 0)} uncertain"
            )
    print_info("Actions         " + (", ".join(item["actions"]) or "None"))


@knowledge_app.command("status")
def status(
    knowledge_id: Optional[str] = typer.Argument(None, help="Show only this AgentOS collection ID."),
    json_output: bool = typer.Option(False, "--json", help="Emit a single JSON document."),
) -> None:
    """Show published pages, refresh history and active work for readable managed collections."""
    payload: Dict[str, Any] = {}
    with _connection(payload, json_output) as client:
        collections = _collections(client, knowledge_id)
        payload["collections"] = collections
        if not json_output:
            if not collections:
                print_info("No managed knowledge collections visible. Check collection read permissions.")
            for item in collections:
                _print_collection(item)
        if any(item.get("error") for item in collections):
            raise CLIError("Some collection details were unavailable. Check the AgentOS logs.")
        if json_output:
            emit_json(payload)


def _print_preview(data: Dict[str, Any]) -> None:
    print_heading(f"Dry run   {data['name']} ({data['knowledge_id']})")
    print_info(f"Source                 {data['source'] or 'Local development source'}")
    print_info(f"Published              {data['published']:,}")
    print_info(f"Discovered             {data['discovered']:,}")
    print_info(f"New paths              {data['new']:,}")
    print_info(f"Needs inspection       {data['needs_inspection']:,} existing paths")
    missing = data["potentially_removed"]
    print_info("Potentially removed    " + ("Unknown" if missing is None else f"{missing:,}"))
    guard = {None: "Unknown", True: "Would block this count", False: "Would allow this count"}[data["shrink_blocked"]]
    print_info("Shrink protection      " + guard + (" (--force)" if data["force"] else ""))
    print_info("Reindex requested      " + ("Yes" if data["reindex"] else "No"))
    print_info("Index links only. A refresh checks page contents and redirects before pruning.")
    if not data["complete"]:
        reasons = ", ".join(code.replace("_", " ") for code in data.get("errors", []))
        print_warning(f"Discovery issues ({data['issue_count']})   {reasons}")


@knowledge_app.command("refresh")
def refresh(
    knowledge_id: Optional[str] = typer.Argument(
        None, help="AgentOS collection ID, required when several are available."
    ),
    force: bool = typer.Option(False, "--force", help="Allow a drop below half the published page count."),
    reindex: bool = typer.Option(False, "--reindex", help="Regenerate all embeddings. Additional costs may apply."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Compare index links without publishing or embedding."),
    verify: bool = typer.Option(
        False, "--verify", help="Require published pages after refresh. Requires collection read access."
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit a single JSON document."),
) -> None:
    """Refresh the configured site and wait for publication."""
    if dry_run and verify:
        raise handle_cli_error(CLIError("--verify requires a real refresh. Remove --verify to preview."), json_output)
    payload: Dict[str, Any] = {}
    with _connection(payload, json_output) as client:
        params = {"knowledge_id": knowledge_id} if knowledge_id is not None else None
        options = {"force": force, "reindex": reindex}
        if dry_run:
            preview = _data(
                client.post(
                    "/knowledge/refresh/preview",
                    params=params,
                    json=options,
                    timeout=60,
                )
            )
            if (
                not isinstance(preview, dict)
                or not preview.get("knowledge_id")
                or not isinstance(preview.get("complete"), bool)
            ):
                raise CLIError("Invalid knowledge preview from AgentOS.")
            if knowledge_id is not None and preview["knowledge_id"] != knowledge_id:
                raise CLIError("AgentOS returned a different knowledge collection.")
            payload.update(preview, dry_run=True)
            if not json_output:
                _print_preview(preview)
            if not preview["complete"]:
                raise CLIError("Discovery was incomplete. No refresh was submitted.")
            if preview["shrink_blocked"]:
                raise CLIError("Shrink protection would block this page count. Check the source index.")
            if json_output:
                emit_json(payload)
            return
        if verify:
            params = {**(params or {}), "require_read": "true"}
        if not json_output:
            print_info("Refreshing knowledge at " + payload["target"])
        if reindex:
            print_warning("Reindexing every page may incur additional embedding costs.")
        receipt = _response(
            client.post(
                "/knowledge/refresh",
                params=params,
                json=options,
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
                    f"{report.get(k, 0)} {k}" for k in ("new", "changed", "removed", "skipped", "failed", "uncertain")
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
        if verify:
            count = _collections(client, receipt["knowledge_id"])[0]["page_count"]
            if count is None:
                # A busy reader can reject the count. Retry only the read, never the refresh.
                time.sleep(POLL_SECONDS)
                count = _collections(client, receipt["knowledge_id"])[0]["page_count"]
            payload["page_count"] = count
            if count is None:
                raise CLIError("Refresh finished but the published count is unavailable.")
            if not count:
                raise CLIError("Refresh finished but the collection has no published pages.")
            if not json_output:
                print_info(f"Verified {count:,} published pages.")
    if json_output:
        emit_json(payload)
    else:
        print_success("Already up to date." if report["status"] == "unchanged" else "Refresh complete.")
