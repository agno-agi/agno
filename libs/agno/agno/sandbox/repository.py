"""The repositories a sandboxed agent has ready: cloned into each new sandbox before the model starts.

A sandbox starts empty and its agent clones what the work needs with git. The repositories listed
on the agent are cloned for it first, each at one branch and one commit deep, under
``/workspace/<name>``. The list saves the agent a step; it does not limit what the agent may clone.
A repository that cannot be cloned is recorded with the reason and the turn goes on without it.
"""

import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit, urlunsplit

from agno.sandbox.base import SandboxError

# Variables a GitHub token is read from. The clone step takes the first one set in this order.
TOKEN_VARIABLES = ("GITHUB_READ_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")
# The agent's own git also pushes, so it takes a token that can write first.
AGENT_TOKEN_VARIABLES = ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_READ_TOKEN")
# The longest one git command may take while a repository is made ready.
_GIT_SECONDS = 300
# The most repositories of a workspace a turn reports, the longest one git command may take for the
# report, and the longest the whole report may take.
_REPORTED = 20
_REPORT_SECONDS = 10
# Seconds each GitHub request of the start-up report may take: shutdown waits on one that is running.
_REPORT_HTTP_SECONDS = 5
REPORT_BUDGET_SECONDS = 15.0


@dataclass(frozen=True)
class Repository:
    """A GitHub repository cloned into each new sandbox of an agent, at one branch.

    With no branch named, the clone is of the repository's own default branch.
    """

    url: str
    branch: Optional[str] = None

    def __post_init__(self) -> None:
        # A clone URL ending in .git or a slash is the same repository: it is kept in one form.
        object.__setattr__(self, "url", validate_repository({"url": self.url, "branch": self.branch})["url"])

    @property
    def slug(self) -> str:
        """owner/name."""
        return "/".join(self.url.split("/")[-2:])


def validate_repository(value: Any) -> Dict[str, Optional[str]]:
    """Validate repository configuration without Git or network access."""
    if not isinstance(value, dict) or "url" not in value or not set(value) <= {"url", "branch"}:
        raise ValueError("repository takes a url and, optionally, a branch")
    url, branch = value["url"], value.get("branch")
    if isinstance(url, str):
        url = url.rstrip("/").removesuffix(".git")
    if (
        not isinstance(url, str)
        or not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", url)
        or any(part in (".", "..") for part in url.split("/")[-2:])
    ):
        raise ValueError("repository.url must be a GitHub HTTPS repository without credentials")
    # No branch named: the repository's own default branch.
    if branch is None:
        return {"url": url, "branch": None}
    # git check-ref-format --branch rules, without requiring Git on the service host.
    if (
        not isinstance(branch, str)
        or not branch
        or branch == "HEAD"
        or branch.startswith("-")
        or branch.endswith(".")
        or ".." in branch
        or "@{" in branch
        or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", branch)
        or any(not part or part.startswith(".") or part.endswith(".lock") for part in branch.split("/"))
    ):
        raise ValueError("repository.branch must be a valid Git branch name")
    return {"url": url, "branch": branch}


def validate_repositories(value: Any) -> List[Dict[str, Optional[str]]]:
    """Validate a list of repositories; one URL is listed once."""
    if not isinstance(value, list):
        raise ValueError("repositories must be a list of repositories with url and branch")
    found = [validate_repository(item) for item in value]
    if len({str(item["url"]).lower() for item in found}) != len(found):
        raise ValueError("repositories lists one repository twice")
    return found


def ready_repositories(repository: Any, repositories: Any) -> List[Repository]:
    """An agent's ready repositories in order: its single ``repository`` first, then ``repositories``.

    A repository listed twice at the same branch is kept once. Listed twice at different branches, it is
    refused: only one clone of it can be ready.
    """
    found: List[Repository] = []
    for item in [repository, *(repositories or [])]:
        if item is None:
            continue
        if not isinstance(item, Repository):
            raise TypeError("agent.repository and agent.repositories take Repository(url, branch)")
        same = next((other for other in found if other.url.lower() == item.url.lower()), None)
        if same is None:
            found.append(item)
        elif same.branch != item.branch:
            raise ValueError(
                f"{item.url} is listed twice, at branch {same.branch or 'default'} and at branch "
                f"{item.branch or 'default'}. List it once."
            )
    return found


def validate_repository_override(
    metadata: Any, repository: Optional[Mapping[str, Optional[str]]]
) -> Optional[Dict[str, str]]:
    """Validate an optional first-turn commit or branch for the agent's first ready repository."""
    if metadata is None:
        return None
    if not isinstance(metadata, dict):
        raise ValueError("Run metadata must be a JSON object")
    if "repository" not in metadata:
        return None
    value = metadata["repository"]
    if not isinstance(value, dict) or set(value) not in ({"commit"}, {"branch"}):
        raise ValueError("metadata.repository requires exactly commit or branch; url cannot be overridden")
    if repository is None:
        raise ValueError("metadata.repository requires a ready repository: repositories=[Repository(...)]")
    if "branch" in value:
        validate_repository({**repository, "branch": value["branch"]})
        return dict(value)
    if not isinstance(value["commit"], str) or not re.fullmatch(r"[0-9a-fA-F]{40}", value["commit"]):
        raise ValueError("metadata.repository.commit must be a full 40-hex commit SHA")
    return {"commit": value["commit"].lower()}


class RepositoryPreparationError(SandboxError):
    """A retryable preparation failure before any model or tools have run."""


def directory_names(repositories: Sequence[Mapping[str, Any]]) -> List[str]:
    """The folder under the workspace each repository is cloned to: its name, or owner-name when
    two listed repositories share a name or the name is hidden."""
    names = [item["url"].split("/")[-1] for item in repositories]
    lowered = [name.lower() for name in names]
    wanted = [
        "-".join(item["url"].split("/")[-2:]) if lowered.count(name.lower()) > 1 or name.startswith(".") else name
        for item, name in zip(repositories, names)
    ]
    # owner-name can still equal another repository's name (acme/api and third/acme-api): number repeats.
    taken: set = set()
    folders: List[str] = []
    for name in wanted:
        folder, number = name, 2
        while folder.lower() in taken:
            folder, number = f"{name}-{number}", number + 1
        taken.add(folder.lower())
        folders.append(folder)
    return folders


def _exclude_uploads(checkout: Path) -> None:
    """Keep attachments staged under the checkout's .agno/ out of git status and git add."""
    exclude = checkout / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    existing = exclude.read_text() if exclude.is_file() else ""
    if "/.agno/" not in existing.splitlines():
        with exclude.open("a") as handle:
            handle.write(("" if not existing or existing.endswith("\n") else "\n") + "/.agno/\n")


def _token(environment: Mapping[str, str], order: Sequence[str] = TOKEN_VARIABLES) -> Optional[str]:
    return next((environment[name] for name in order if environment.get(name)), None)


def _git_environment(token: Optional[str]) -> Dict[str, str]:
    """A child environment for git that reads no configuration, helper or hook but ours.

    The token exists only in this environment: never in argv, a remote URL, or a Git config file.
    """
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    for name in TOKEN_VARIABLES:
        env.pop(name, None)
    # git's own wording decides what a failure is, so it speaks one language here.
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C")
    settings = [("http.followRedirects", "false"), ("credential.helper", ""), ("core.hooksPath", os.devnull)]
    if token:
        encoded = base64.b64encode(("x-access-token:" + token).encode()).decode()
        settings.append(("http.https://github.com/.extraheader", "Authorization: Basic " + encoded))
    env["GIT_CONFIG_COUNT"] = str(len(settings))
    for index, (key, value) in enumerate(settings):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    return env


# What git runs when it needs a user name and password for github.com: the sandbox's token, read from the
# environment at that moment, in the order of AGENT_TOKEN_VARIABLES.
_CREDENTIAL_KEY = "credential.https://github.com.helper"
_CREDENTIAL_HELPER = (
    '!f() { test "$1" = get || exit 0; t="${GH_TOKEN:-${GITHUB_TOKEN:-$GITHUB_READ_TOKEN}}"; '
    'test -n "$t" && echo username=x-access-token && echo "password=$t"; }; f'
)


def git_sign_in(home: Path) -> None:
    """Let the agent's own git reach GitHub with the sandbox's token: clone a private repository, fetch, push.

    One line in the git configuration of the harness home tells git to ask the environment for the token
    each time it needs one. The token is written nowhere: not in this file, a remote URL or a clone. It
    works on any image that has git, for each of the token names, and beside a helper the image sets up
    itself. Never raises: an agent without it is where it was before.
    """
    if not _token(os.environ):
        return
    config = home / ".gitconfig"
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    try:
        home.mkdir(parents=True, exist_ok=True)
        found = subprocess.run(
            ["git", "config", "--file", str(config), "--get-all", _CREDENTIAL_KEY],
            env=env,
            capture_output=True,
            text=True,
            timeout=_REPORT_SECONDS,
        )
        if _CREDENTIAL_HELPER in found.stdout.splitlines():
            return
        subprocess.run(
            ["git", "config", "--file", str(config), "--add", _CREDENTIAL_KEY, _CREDENTIAL_HELPER],
            env=env,
            capture_output=True,
            timeout=_REPORT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return


class _GitFailed(Exception):
    """One git command failed: the last line git said, or why it could not run."""

    # Whether GitHub refused the sign-in itself, and whether git ran out of its time.
    sign_in = False
    timed_out = False


def _git(cwd: Path, env: Dict[str, str], *args: str, seconds: int = _GIT_SECONDS) -> str:
    try:
        result = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        late = _GitFailed(f"git took over {seconds} seconds and was stopped")
        late.timed_out = True
        raise late from None
    except OSError as error:
        raise _GitFailed(f"git could not run: {type(error).__name__}") from None
    if result.returncode:
        lines = [line.strip() for line in result.stderr.splitlines() if line.strip()]
        said = lines[-1] if lines else "git gave no reason"
        refused = any(sign in said for sign in ("could not read Username", "Authentication failed"))
        # A repository that is not there, as git and GitHub word it. A branch that is not there is said as it is.
        if refused or re.search(r"[Rr]epository( '[^']*')? not found", said):
            said = "it is private or missing, or the sandbox's token does not reach it"
        # What git says goes into the agent's instructions: one short line of plain characters.
        failure = _GitFailed("".join(c for c in said if c.isprintable())[:200])
        failure.sign_in = refused
        raise failure
    return result.stdout.strip()


def _clone(
    repository: Mapping[str, Optional[str]], target: Path, staging: Path, override: Optional[Dict[str, str]]
) -> Tuple[Optional[str], str]:
    """Clone one branch, one commit deep, to target. Returns the branch it is on and the commit it is at.

    With no branch named, git clones the repository's own default branch.
    """
    branch = (override or {}).get("branch", repository.get("branch"))
    url = str(repository["url"])
    commit = (override or {}).get("commit")
    token = _token(os.environ)

    def attempt(env: Dict[str, str]) -> Tuple[Optional[str], str]:
        cloned = branch
        if staging.exists():
            shutil.rmtree(staging)
        if commit is None:
            named = ["--branch", cloned] if cloned else []
            _git(staging.parent, env, "clone", "--quiet", "--depth=1", *named, url, staging.name)
            if not cloned:
                cloned = _git(staging, env, "symbolic-ref", "--quiet", "--short", "HEAD")
        else:
            # A commit is fetched by its id: the branch it was on may be gone.
            staging.mkdir(parents=True)
            _git(staging, env, "init", "--quiet")
            _git(staging, env, "remote", "add", "origin", url)
            _git(staging, env, "fetch", "--quiet", "--depth=1", "origin", commit)
            _git(staging, env, "checkout", "--quiet", "--detach", commit)
        # A clone of one branch fetches only that branch afterwards. The agent works in this clone as
        # in any other, so later fetches bring every branch it asks for.
        _git(staging, env, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
        head = _git(staging, env, "rev-parse", "HEAD")
        staging.rename(target)
        return cloned, head

    try:
        return attempt(_git_environment(token))
    except _GitFailed as first:
        # A token that GitHub rejects, or that an organisation does not allow, also fails a public
        # repository, which needs none. So any failure but running out of time is tried once without it.
        if not token or first.timed_out:
            raise
        try:
            return attempt(_git_environment(None))
        except _GitFailed as second:
            # Without the token git says what is really wrong, such as a branch that does not exist. When
            # it only asks for a sign-in, the repository is private and the first answer is the reason;
            # so it is when the second try ran out of time.
            raise (first if second.sign_in or second.timed_out else second) from None


def _legacy(workspace: Path, native: Path) -> Optional[Dict[str, Any]]:
    """The state of a session that began with one repository pinned at workspace/repository."""
    marker = native / "repository.json"
    if not marker.exists():
        return None
    target = workspace / "repository"
    entry: Dict[str, Any] = {"path": str(target)}
    try:
        pin = json.loads(marker.read_text())
        entry.update({key: pin[key] for key in ("url", "branch", "commit") if isinstance(pin.get(key), str)})
    except (OSError, ValueError, AttributeError):
        pass
    return {"cwd": str(target) if target.is_dir() else str(workspace), "repositories": [entry]}


def _prepare(
    repositories: Sequence[Mapping[str, Any]],
    workspace: Path,
    native: Path,
    *,
    resume: bool = False,
    override: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Clone the listed repositories this session has not been given yet, and return the session's state.

    The state is kept beside the harness home: the folder the agent starts in, fixed on the first turn,
    and one entry per listed repository with the commit it was cloned at or the reason it was not.
    A repository is tried once per session; what the agent does with its folder afterwards is its own.
    """
    legacy = _legacy(workspace, native)
    if legacy is not None:
        if (workspace / "repository" / ".git").is_dir():
            _exclude_uploads(workspace / "repository")
        return legacy
    marker = native / "repositories.json"
    state: Dict[str, Any] = {"repositories": []}
    if marker.is_file():
        try:
            loaded = json.loads(marker.read_text())
            if isinstance(loaded, dict) and isinstance(loaded.get("repositories"), list):
                state = loaded
        except (OSError, ValueError):
            pass
    known = {entry.get("url") for entry in state["repositories"] if isinstance(entry, dict)}
    staging = workspace / ".repository-prepare"
    try:
        for index, (repository, name) in enumerate(zip(repositories, directory_names(repositories))):
            if repository["url"] in known:
                continue
            target = workspace / name
            entry: Dict[str, Any] = {"url": repository["url"], "path": str(target)}
            if repository.get("branch"):
                entry["branch"] = repository["branch"]
            if target.exists():
                entry["error"] = f"{target} already exists"
            else:
                try:
                    workspace.mkdir(parents=True, exist_ok=True)
                    branch, commit = _clone(repository, target, staging, override if index == 0 else None)
                    entry["commit"] = commit
                    if branch:
                        entry["branch"] = branch
                except _GitFailed as error:
                    entry["error"] = str(error)
                except OSError as error:
                    entry["error"] = f"the workspace could not be written: {type(error).__name__}"
            state["repositories"].append(entry)
        if "cwd" not in state:
            # The harness keeps its conversation by the folder it starts in, so the folder never moves:
            # a conversation that began in the workspace stays there.
            cloned = [entry for entry in state["repositories"] if entry.get("commit")]
            inside = len(repositories) == 1 and cloned and not resume
            state["cwd"] = cloned[0]["path"] if inside else str(workspace)
        native.mkdir(parents=True, exist_ok=True)
        temporary = native / "repositories.json.tmp"
        temporary.write_text(json.dumps(state, sort_keys=True))
        temporary.replace(marker)
    except OSError:
        raise RepositoryPreparationError("Repository preparation failed; check workspace storage") from None
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    cwd = Path(state["cwd"])
    if (cwd / ".git").is_dir():
        _exclude_uploads(cwd)
    return state


async def _aprepare(
    repositories: Sequence[Mapping[str, Any]],
    workspace: Path,
    native: Path,
    *,
    resume: bool = False,
    override: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    # Drain filesystem work before cancellation can hand this workspace to a retry.
    from agno.sandbox.checkpoint import _thread

    return await _thread(_prepare, repositories, workspace, native, resume=resume, override=override)


def without_credentials(url: str) -> str:
    """A remote URL with any user name, password or token removed. Never raises."""
    try:
        parts = urlsplit(url)
        if not parts.scheme or not parts.hostname:
            return url
        host = parts.hostname + (f":{parts.port}" if parts.port else "")
        return urlunsplit((parts.scheme, host, parts.path, "", ""))
    except ValueError:
        # A remote that is no URL, such as ssh://git@host:owner/name: what follows the last @ holds no secret.
        return url.rsplit("@", 1)[-1] if "://" in url else url


def _workspace_repositories(workspace: Path, budget: float = REPORT_BUDGET_SECONDS) -> List[Dict[str, str]]:
    """The git repositories in the workspace as a turn left them: folder, remote, branch and commit.

    Looks at the workspace, its own folders and the folders inside them, for no longer than ``budget``
    seconds: what it has found by then is what it returns.
    """
    end = time.monotonic() + budget

    def left() -> int:
        return max(1, min(_REPORT_SECONDS, int(end - time.monotonic())))

    env = _git_environment(None)
    found: List[Dict[str, str]] = []
    try:
        first = sorted(item for item in workspace.iterdir() if item.is_dir() and not item.is_symlink())
    except OSError:
        return found
    # The workspace itself is a clone when the agent cloned into the folder it started in.
    candidates: List[Path] = [workspace] if (workspace / ".git").exists() else []
    for folder in first:
        if (folder / ".git").exists():
            candidates.append(folder)
            continue
        try:
            candidates.extend(
                item
                for item in sorted(folder.iterdir())
                if item.is_dir() and not item.is_symlink() and (item / ".git").exists()
            )
        except OSError:
            continue
    for folder in candidates[:_REPORTED]:
        if time.monotonic() >= end:
            break
        try:
            entry = {"path": str(folder), "commit": _git(folder, env, "rev-parse", "HEAD", seconds=left())}
        except _GitFailed:
            continue
        for key, args in (
            ("branch", ("symbolic-ref", "--quiet", "--short", "HEAD")),
            ("url", ("config", "--get", "remote.origin.url")),
        ):
            try:
                value = _git(folder, env, *args, seconds=left())
            except _GitFailed:
                continue
            if value:
                entry[key] = without_credentials(value) if key == "url" else value
        found.append(entry)
    return found


def agent_note(state: Mapping[str, Any], workspace: str = "/workspace") -> str:
    """What a sandboxed coding agent is told about its sandbox: what is ready, and how to get the rest."""
    entries = [entry for entry in state.get("repositories") or [] if isinstance(entry, dict)]
    ready = [entry for entry in entries if entry.get("commit") and entry.get("url")]
    failed = [entry for entry in entries if entry.get("error") and entry.get("url")]
    lines = ["You work in a sandbox of your own."]
    if ready:
        listed = "; ".join(
            f"{entry['path']} is {entry['url']}"
            + (f" on branch {entry['branch']}" if entry.get("branch") else f" at commit {entry['commit'][:12]}")
            for entry in ready
        )
        lines.append(
            f"Cloned and ready, one commit deep: {listed}. Fetch more history or another branch when you need it."
        )
    else:
        lines.append("No repository is cloned yet.")
    for entry in failed:
        lines.append(
            f"{entry['url']} could not be cloned ({entry['error']}): clone it yourself when the work needs it."
        )
    lines.append(
        f"Clone any other repository the work needs under {workspace} with git: a repository, a branch or a "
        "pull request. Before you work in a repository, read its AGENTS.md or CLAUDE.md when it has one. "
        "Make a change on a new branch. Use a git worktree only for two pieces of work side by "
        "side: every file here counts toward the sandbox's memory, and a worktree is a second copy of them."
    )
    lines.append(
        "Nothing keeps running between turns, so finish or stop background commands before you end a turn, "
        "and wait for a clone to finish."
    )
    return " ".join(lines)


# ---------------------------------------------------------------------------
# What a token reaches, checked from the AgentOS host
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RepositoryAccess:
    """What one token can do with one repository. ``read`` is None when GitHub could not be asked."""

    slug: str
    read: Optional[bool]
    push: bool = False
    detail: str = ""


def _github_get(path: str, token: Optional[str], timeout: float = 10) -> Tuple[int, Dict[str, Any]]:
    import urllib.error
    import urllib.request

    headers = {"Accept": "application/vnd.github+json", "User-Agent": "agno"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request("https://api.github.com" + path, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            body = json.loads(response.read().decode() or "{}")
            return response.status, body if isinstance(body, dict) else {}
    except urllib.error.HTTPError as error:
        return error.code, {}


def _check_token(token: Optional[str], timeout: float = 10) -> Tuple[Optional[bool], str]:
    """Whether GitHub accepts the token, and the account it belongs to. None when GitHub could not be asked."""
    if not token:
        return False, ""
    try:
        status, body = _github_get("/user", token, timeout)
    except (OSError, ValueError):
        return None, ""
    if status == 200:
        return True, str(body.get("login") or "")
    # An installation token is valid and has no user.
    if status == 403:
        return True, ""
    return (False, "") if status == 401 else (None, "")


def _git_advertised(slug: str, service: str, token: Optional[str], timeout: float = 10) -> int:
    """The status GitHub gives git for the first request of a clone (upload-pack) or a push (receive-pack).

    It is the request git itself starts with, so the answer is what a clone or a push would get, for every
    kind of token, and nothing is changed by asking. The repository API reports the account's rights, which
    a fine-grained token may not have.
    """
    import urllib.error
    import urllib.request

    headers = {"User-Agent": "git/agno"}
    if token:
        headers["Authorization"] = "Basic " + base64.b64encode(("x-access-token:" + token).encode()).decode()
    url = f"https://github.com/{slug}.git/info/refs?service=git-{service}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as response:  # noqa: S310
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)


def check_access(
    repository: Repository, token: Optional[str], push_token: Optional[str] = None, timeout: float = 10
) -> RepositoryAccess:
    """Ask GitHub whether the token can clone the repository and push to it. Never raises.

    ``push_token`` is the token the agent's own git pushes with, when it is another one than the clone
    step's. ``timeout`` is the seconds each GitHub request may take.
    """
    slug = repository.slug
    push_token = push_token or token
    try:
        status = _git_advertised(slug, "upload-pack", token, timeout)
        if status != 200 and token:
            # A token that does not reach the repository also hides a public one.
            if _git_advertised(slug, "upload-pack", None, timeout) == 200:
                return RepositoryAccess(slug, True, False, "the repository is public; the token does not reach it")
        if status != 200:
            return RepositoryAccess(slug, False, False, "private or missing")
        push = bool(push_token) and _git_advertised(slug, "receive-pack", push_token, timeout) == 200
    except (OSError, ValueError) as error:
        return RepositoryAccess(slug, None, False, f"GitHub could not be asked: {type(error).__name__}")
    return RepositoryAccess(slug, True, push)


async def acheck_access(
    repository: Repository, token: Optional[str], push_token: Optional[str] = None, timeout: float = 10
) -> RepositoryAccess:
    return await asyncio.to_thread(check_access, repository, token, push_token, timeout)


def _access_lines(
    names: str,
    token: Optional[str],
    repositories: Sequence[Repository],
    push_token: Optional[str] = None,
    stop: Optional[threading.Event] = None,
) -> List[Tuple[str, str]]:
    """The log lines for a sandbox's token and the repositories listed with it, each with its level.

    ``token`` is the one the clone step uses. ``push_token`` is the one the agent's own git uses, said
    only when it is another one: the push line of each repository is about that token. When ``stop`` is
    set, no further request is made and the lines so far are returned.
    """
    lines: List[Tuple[str, str]] = []

    def stopped() -> bool:
        return stop is not None and stop.is_set()

    if not token:
        lines.append(
            (
                "info",
                f"{names}: no GitHub token in the sandbox ({', '.join(TOKEN_VARIABLES[:-1])} or {TOKEN_VARIABLES[-1]}). "
                "Public repositories can be cloned; nothing can be pushed.",
            )
        )
    elif not stopped():
        accepted, account = _check_token(token, _REPORT_HTTP_SECONDS)
        if accepted:
            lines.append(("info", f"{names}: GitHub token accepted" + (f" (account {account})." if account else ".")))
        elif accepted is False:
            lines.append(
                ("error", f"{names}: GitHub rejected the sandbox's token. Only public repositories can be cloned.")
            )
        else:
            lines.append(("debug", f"{names}: GitHub could not be asked about the sandbox's token."))
    if push_token and push_token != token and not stopped():
        accepted, account = _check_token(push_token, _REPORT_HTTP_SECONDS)
        if accepted:
            lines.append(
                (
                    "info",
                    f"{names}: a second GitHub token, the one its own git pushes with, is accepted"
                    + (f" (account {account})." if account else "."),
                )
            )
        elif accepted is False:
            lines.append(("error", f"{names}: GitHub rejected the token its own git pushes with."))
    for repository in repositories:
        if stopped():
            break
        access = check_access(repository, token, push_token, _REPORT_HTTP_SECONDS)
        if access.read and access.push:
            lines.append(("info", f"{names}: {access.slug} can be cloned and pushed to."))
        elif access.read and token:
            lines.append(("info", f"{names}: {access.slug} can be cloned. The token cannot push to it."))
        elif access.read:
            lines.append(("info", f"{names}: {access.slug} can be cloned."))
        elif access.read is None:
            lines.append(("debug", f"{names}: {access.slug} was not checked ({access.detail})."))
        elif token:
            lines.append(
                (
                    "error",
                    f"{names}: {access.slug} cannot be cloned with the sandbox's token ({access.detail}). "
                    "A sandbox starts without it.",
                )
            )
        else:
            lines.append(
                ("info", f"{names}: {access.slug} cannot be cloned without a token. A sandbox starts without it.")
            )
    return lines


def _access_groups(agents: Sequence[Any]) -> List[Tuple[str, Optional[str], List[Repository], Optional[str]]]:
    """Sandboxed agents that share a token and a list of ready repositories, as one line's subject each."""
    groups: Dict[Tuple[Optional[str], Optional[str], Tuple[str, ...]], Tuple[List[str], List[Repository]]] = {}
    for agent in agents:
        sandbox = getattr(agent, "sandbox", None)
        if sandbox is None:
            continue
        ready = ready_repositories(getattr(agent, "repository", None), getattr(agent, "repositories", None))
        environment = dict(sandbox.env or {})
        key = (_token(environment), _token(environment, AGENT_TOKEN_VARIABLES), tuple(item.url for item in ready))
        groups.setdefault(key, ([], ready))[0].append(str(agent.get_id()))
    return [
        (("Coding agent " if len(ids) == 1 else "Coding agents ") + ", ".join(sorted(set(ids))), token, ready, push)
        for (token, push, _), (ids, ready) in groups.items()
    ]


def log_access(agents: Sequence[Any]) -> None:
    """Log what each sandboxed agent's GitHub token reaches: the token, then every repository the agent has ready.

    It reports and nothing more: no agent, run or start-up depends on the answer, and it never raises.
    Agents that share a token and a list are reported on one line. The token is never logged.
    """
    from agno.utils.log import log_debug, log_error, log_info

    write = {"info": log_info, "error": log_error, "debug": log_debug}
    try:
        for names, token, ready, push_token in _access_groups(agents):
            for level, line in _access_lines(names, token, ready, push_token):
                write[level](line)
    except Exception as error:
        log_debug(f"GitHub access of sandboxed agents was not checked: {type(error).__name__}")


async def alog_access(agents: Sequence[Any]) -> None:
    """Log what each sandboxed agent's GitHub token reaches, as ``log_access`` does, asking GitHub off the event loop."""
    from agno.utils.log import log_debug, log_error, log_info

    write = {"info": log_info, "error": log_error, "debug": log_debug}
    # A cancelled task does not stop a thread it started: the flag tells it to make no further request.
    stop = threading.Event()
    try:
        for names, token, ready, push_token in _access_groups(agents):
            for level, line in await asyncio.to_thread(_access_lines, names, token, ready, push_token, stop):
                write[level](line)
    except asyncio.CancelledError:
        stop.set()
        raise
    except Exception as error:
        log_debug(f"GitHub access of sandboxed agents was not checked: {type(error).__name__}")
