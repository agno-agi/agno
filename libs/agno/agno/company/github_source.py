"""Read a GitHub repository's issues and pull requests as Company Source documents.

    Source(type="github", reference="agno-agi/agno")
    Source(type="github", reference="acme/app", credential_ref="GH_TOKEN",
           config={"kinds": ["issues"], "state": "open", "labels": ["bug"], "days": 30})

Each issue or pull request is one document: its title, state, labels and body, with its web page
as the evidence link. The index lists the items updated in the last ``days`` days, newest first, and
never more than ``MAX_PAGES`` pages of GitHub's list. A run fetches an item once: the list carries
every item whole, so reading and proposing the listed items costs no further request. A public
repository needs no token; GitHub then allows 60 requests an hour for each IP address.
``credential_ref`` names the environment variable that holds a token, for a private repository or a
higher limit. Any variable name works, and a Source that names none sends no token.

A proposal is identified by the repository and the items it cites, so an issue is one Task for a
Goal: through edits to its title, under any proposal key, and after the Task is closed. Anyone can
write an issue, so in a Goal with a GitHub Source a Routine's auto-accept takes proposals only from
the Sources its policy names in ``source_ids``; otherwise they wait in Backlog for a person.
"""

import json
import os
import re
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatch
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import httpx

from agno.company.sources import SourceUnavailable
from agno.db.schemas.sources import source_revision
from agno.knowledge.document import Document

API_URL = "https://api.github.com"
API_VERSION = "2026-03-10"
WEB_URL = "https://github.com"
KINDS = ("issues", "pull_requests")
STATES = ("open", "closed", "all")
DEFAULT_DAYS = 7
MAX_DAYS = 36500
# GitHub returns at most 100 items a page.
PAGE_SIZE = 100
MAX_PAGES = 3
# The events a Source can subscribe to: GitHub sends them as they happen, through the GitHub interface.
# The first two can propose a Task for an issue the Goal does not track yet; the others only update one.
SUBSCRIBE_EVENTS = ("issues.opened", "issues.reopened", "issue_comment.created", "issues.closed")

_REFERENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
_PATH = re.compile(r"(issues|pull)/([1-9][0-9]*)")


def validate_github_source(fields: Dict[str, Any]) -> None:
    """Check a GitHub Source's repository name and config."""
    reference = fields.get("reference")
    if reference is not None and (not _REFERENCE.fullmatch(reference) or reference.split("/")[1] in {".", ".."}):
        raise ValueError("GitHub Sources take owner/repository, such as agno-agi/agno")
    config = fields.get("config")
    if config is None:
        return
    if not isinstance(config, dict) or set(config) - {"kinds", "state", "labels", "days", "subscribe"}:
        raise ValueError("GitHub Source config supports kinds, state, labels, days and subscribe")
    subscribe = config.get("subscribe", [])
    if not isinstance(subscribe, list) or not all(event in SUBSCRIBE_EVENTS for event in subscribe):
        raise ValueError("subscribe must list events from: " + ", ".join(SUBSCRIBE_EVENTS))
    kinds = config.get("kinds", list(KINDS))
    if not isinstance(kinds, list) or not kinds or not all(kind in KINDS for kind in kinds):
        raise ValueError("kinds must list issues, pull_requests or both")
    if config.get("state", "open") not in STATES:
        raise ValueError("state must be open, closed or all")
    labels = config.get("labels", [])
    if not isinstance(labels, list) or not all(
        isinstance(label, str) and label.strip() and "," not in label for label in labels
    ):
        raise ValueError("labels must be a list of label names")
    days = config.get("days", DEFAULT_DAYS)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= MAX_DAYS:
        raise ValueError(f"days must be a whole number of days, from 1 to {MAX_DAYS}")


def _token(source: Dict[str, Any]) -> Optional[str]:
    name = source.get("credential_ref")
    if not name:
        return None
    token = os.getenv(name)
    if not token:
        raise ValueError(f"{name} is not set; this GitHub Source reads its token from it")
    return token


def _get(url: str, token: Optional[str], params: Optional[Dict[str, Any]] = None) -> httpx.Response:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION, "User-Agent": "agno"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        response = httpx.get(url, params=params, headers=headers, timeout=20)
    except httpx.TransportError as exc:
        raise SourceUnavailable("GitHub could not be reached") from exc
    status = response.status_code
    if status == 200:
        return response
    limited = response.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response.headers
    if status == 429 or (status == 403 and limited):
        reset = response.headers.get("x-ratelimit-reset", "")
        until = datetime.fromtimestamp(int(reset), timezone.utc).strftime(" until %H:%M UTC") if reset.isdigit() else ""
        if token:
            raise SourceUnavailable("GitHub rate limit reached" + until)
        raise SourceUnavailable(
            "GitHub rate limit reached"
            + until
            + ": without a token GitHub allows 60 requests an hour for each IP address; "
            "set the Source's credential_ref for a higher limit"
        )
    if status == 401:
        raise ValueError("GitHub rejected the Source's token")
    if status in (301, 404, 410):
        raise ValueError("GitHub repository or item not found; a private repository needs a credential_ref")
    if status == 408 or 500 <= status < 600:
        raise SourceUnavailable(f"GitHub request failed with status {status}")
    raise ValueError(f"GitHub request failed with status {status}")


def _kind(item: Dict[str, Any]) -> str:
    return "pull_requests" if "pull_request" in item else "issues"


def _labels(item: Dict[str, Any]) -> List[str]:
    return sorted(label["name"] if isinstance(label, dict) else str(label) for label in item.get("labels") or [])


def _path(item: Dict[str, Any]) -> str:
    return ("pull/" if _kind(item) == "pull_requests" else "issues/") + str(item["number"])


def _config(source: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in (source.get("config") or {}).items() if key != "metadata"}


def filters(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A config with its defaults filled in, so the same filters written two ways compare equal."""
    config = config or {}
    kinds = config.get("kinds", list(KINDS))
    return {
        "kinds": [kind for kind in KINDS if kind in kinds],
        "state": config.get("state", "open"),
        "labels": sorted(set(config.get("labels") or [])),
        "days": config.get("days", DEFAULT_DAYS),
        "subscribe": [event for event in SUBSCRIBE_EVENTS if event in (config.get("subscribe") or [])],
    }


@lru_cache(maxsize=16)
def _fetched(run_id: str, reference: str, credential_ref: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """The items one run has fetched, by path, so reading or proposing one again costs no request."""
    return {}


def _kept(item: Dict[str, Any]) -> Dict[str, Any]:
    """The part of a GitHub item a document is made from."""
    return {
        key: item[key]
        for key in ("number", "title", "state", "labels", "body", "html_url", "pull_request", "updated_at")
        if key in item
    }


def _since(config: Dict[str, Any]) -> Optional[datetime]:
    """The start of the window, or None when it is longer than GitHub can be asked for."""
    since = datetime.now(timezone.utc) - timedelta(days=config.get("days", DEFAULT_DAYS))
    # GitHub answers a date before 1970 with an empty list, so such a window is sent as no window.
    return since if since.year >= 1971 else None


def _matches_filters(item: Dict[str, Any], config: Dict[str, Any]) -> bool:
    """An explicit item read can succeed outside the index. Only matching items can renew earlier evidence."""
    state = config.get("state", "open")
    labels = {label.casefold() for label in _labels(item)}
    since = _since(config)
    return (
        state in ("all", item["state"])
        and all(label.casefold() in labels for label in config.get("labels") or [])
        and (
            since is None or bool(item.get("updated_at") and item["updated_at"] >= since.strftime("%Y-%m-%dT%H:%M:%SZ"))
        )
    )


def describe(source: Dict[str, Any]) -> str:
    """One sentence that says what the Source's index lists."""
    config = _config(source)
    kinds = config.get("kinds", list(KINDS))
    what = " and ".join(kind.replace("_", " ") for kind in KINDS if kind in kinds)
    state = {"open": "Open", "closed": "Closed", "all": "Open and closed"}[config.get("state", "open")]
    labels = config.get("labels") or []
    labelled = f" labelled {' and '.join(labels)}" if labels else ""
    days = config.get("days", DEFAULT_DAYS)
    window = "" if _since(config) is None else ", updated in the last " + ("day" if days == 1 else f"{days} days")
    return f"{state} {what} of {source['reference']}{labelled}{window}."


@lru_cache(maxsize=32)
def _listing(
    run_id: str, reference: str, credential_ref: Optional[str], config_json: str
) -> Tuple[Tuple[Dict[str, Any], ...], bool]:
    """One run lists a repository once, so paging stays stable and requests stay few."""
    config = json.loads(config_json)
    kinds = config.get("kinds", list(KINDS))
    query: Dict[str, Any] = {"state": config.get("state", "open"), "sort": "updated", "direction": "desc"}
    since = _since(config)
    if since is not None:
        query["since"] = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    query["per_page"] = PAGE_SIZE
    if config.get("labels"):
        query["labels"] = ",".join(config["labels"])
    token = _token({"credential_ref": credential_ref})
    url = f"{API_URL}/repos/{reference}/issues"
    params: Optional[Dict[str, Any]] = query
    more = False
    entries: List[Dict[str, Any]] = []
    fetched = _fetched(run_id, reference, credential_ref)
    for _ in range(MAX_PAGES):
        response = _get(url, token, params)
        fetched.update({_path(item): _kept(item) for item in response.json()})
        entries.extend(
            {
                "path": _path(item),
                "link": item["html_url"],
                "title": item["title"],
                "state": item["state"],
                "labels": _labels(item),
                "updated_at": item["updated_at"],
            }
            for item in response.json()
            if _kind(item) in kinds
        )
        following = response.links.get("next", {}).get("url")
        more = following is not None
        if following is None:
            break
        if not following.startswith(API_URL + "/"):
            raise ValueError("GitHub returned a next page outside its API")
        # The next page's address carries the query; sending params again would replace it.
        url, params = following, None
    return tuple(entries), more


def list_items(
    source: Dict[str, Any], run_id: str, pattern: Optional[str] = None
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """The Source's index: one entry for each issue or pull request, and a note when the list was cut."""
    entries, more = _listing(
        run_id, source["reference"], source.get("credential_ref"), json.dumps(_config(source), sort_keys=True)
    )
    notes = {}
    if more:
        notes = {
            "note": f"GitHub has more matching items; these are from the {MAX_PAGES * PAGE_SIZE} most recently updated."
        }
    elif not entries:
        # GitHub answered, so an empty list is a finished check and not a failed read.
        notes = {"note": "No issue or pull request matches right now. This Source lists: " + describe(source)}
    if not pattern:
        return list(entries), notes
    # A plain word finds the titles that contain it; a pattern with wildcards is matched as written.
    glob = pattern.lower() if any(mark in pattern for mark in "*?[") else f"*{pattern.lower()}*"
    matching = [entry for entry in entries if fnmatch(entry["title"].lower(), glob)]
    if entries and not matching:
        unmatched = f"No title matches {pattern!r}. Without a pattern this Source lists {len(entries)} items."
        notes = {"note": " ".join([*notes.values(), unmatched])}
    return matching, notes


def read_items(source: Dict[str, Any], paths: Optional[List[str]], run_id: Optional[str] = None) -> List[Document]:
    """Read the selected issues and pull requests: from what the run fetched, or one request each."""
    if not paths:
        raise ValueError("Select GitHub items by a path from the Source index")
    kinds = _config(source).get("kinds", list(KINDS))
    token = _token(source)
    # With no run, as when a Task is accepted, every item is fetched from GitHub again.
    fetched = _fetched(run_id, source["reference"], source.get("credential_ref")) if run_id else {}
    documents = []
    # A path given twice is read once, so an issue cited twice is one piece of evidence.
    for path in dict.fromkeys(paths):
        match = _PATH.fullmatch(path)
        if match is None:
            raise ValueError("A GitHub Source path is issues/<number> or pull/<number>")
        item = fetched.get(path)
        if item is None:
            # GitHub serves a pull request from the issues endpoint too.
            item = _kept(_get(f"{API_URL}/repos/{source['reference']}/issues/{match.group(2)}", token).json())
            fetched[_path(item)] = item
        if _kind(item) not in kinds:
            raise ValueError("This Source does not include " + _kind(item).replace("_", " "))
        kind = "Pull request" if _kind(item) == "pull_requests" else "Issue"
        content = (
            f"# {item['title']}\n\n"
            f"{kind} #{item['number']} in {source['reference']}\n"
            f"State: {item['state']}\n"
            f"Labels: {', '.join(_labels(item)) or 'none'}\n\n"
            f"{item.get('body') or ''}"
        )
        metadata: Dict[str, Any] = {"url": item["html_url"]}
        if source_revision(source):
            metadata["matches_filters"] = _matches_filters(item, _config(source))
        documents.append(Document(name=_path(item), content=content, meta_data=metadata))
    return documents


def subscribed_events(source: Dict[str, Any]) -> List[str]:
    """The events this Source receives as they happen. Empty for a Source only a Routine reads."""
    return list(_config(source).get("subscribe") or [])


def item_path(item: Dict[str, Any]) -> str:
    """The index path of an issue or pull request as GitHub sends it: issues/<number> or pull/<number>."""
    return _path(item)


def matches_source(source: Dict[str, Any], item: Dict[str, Any]) -> Optional[str]:
    """Why an item GitHub sent is outside what this Source lists, or None when the Source lists it."""
    config = _config(source)
    if _kind(item) not in config.get("kinds", list(KINDS)):
        return "this Source does not include " + _kind(item).replace("_", " ")
    if not _matches_filters(item, config):
        return "outside this Source's filters: " + describe(source)
    return None


def remember_item(source: Dict[str, Any], run_id: str, item: Dict[str, Any]) -> str:
    """Keep an item GitHub already sent, so the run that proposes from it asks GitHub for nothing.

    A webhook delivery carries the issue as the REST API returns it. run_id is the run that will
    read the Source. Returns the item's path.
    """
    revision = source_revision(source)
    reader_run = f"{run_id}:{revision}" if revision else run_id
    path = _path(item)
    _fetched(reader_run, source["reference"], source.get("credential_ref"))[path] = _kept(item)
    return path


def proposal_identity(source: Dict[str, Any], links: List[str]) -> List[Any]:
    """What makes two proposals the same one: the repository and the issues or pull requests cited."""
    return ["github", source["reference"].lower(), sorted(paths_for_links(source, links))]


def paths_for_links(source: Dict[str, Any], links: List[str]) -> List[str]:
    """The index paths of evidence links, which must be items of this repository."""
    prefix = f"{WEB_URL}/{source['reference']}/".lower()
    paths = []
    for link in links:
        path = link[len(prefix) :]
        if not link.lower().startswith(prefix) or _PATH.fullmatch(path) is None:
            raise ValueError("Proposal evidence must link to issues or pull requests of this Source's repository")
        paths.append(path)
    return paths
