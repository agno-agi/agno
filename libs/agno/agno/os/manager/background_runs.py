"""Super Agent's run tools: the ordinary ones, plus starting a run in the background and reading it.

A background run does not go through the component directly. The tool makes every check a run in
the turn makes, then enters the component's own run route in process with background on, under the
person's authority. The route puts the run on the durable queue when it is on, and starts it as a
task in the server's memory when it is not. The tool returns a receipt and the turn goes on.

The run is recorded in the conversation's linked work, and stores which conversation asked for it.
While it is going, no other run of that component may start from the conversation, in the turn or in
the background: nothing else stops two runs from writing one session at once.

An agent that works in a sandbox changes a checkout the AgentOS host does not hold. read_sandbox_changes
reads what such an agent changed, from the checkout its sandbox saved when its last run completed.
"""

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote
from weakref import ReferenceType, ref

from agno.db.base import AsyncBaseDb
from agno.db.schemas.scheduler import REQUESTED_FROM_METADATA_KEY
from agno.os.manager import linked_work
from agno.os.manager.linked_work import (
    _RUN_ENDED,
    _RUN_LIVE,
    _UNREAD,
    RUN_STATUS_MEANING,
    _entries,
    aget_stored_run,
    get_stored_run,
    link_run,
    read_run,
    run_entry,
    run_holds_session,
    run_state,
    stored_run,
)
from agno.registry._reserved import RESERVED_MANAGER_IDS
from agno.run.authorization import requires_permission
from agno.run.background import voice_turn_progress
from agno.tools.studio_runner import StudioRunnerError, StudioRunnerTools
from agno.utils.log import logger

# The most of a saved result check_background_run or get_company_task_status returns in one call. A longer
# result is cut, the result says so, and offset reads on from the cut.
RESULT_LENGTH = 6000


def result_part(content: str, offset: Any = 0, run_id: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """The part of a saved result one call returns, and a note when that is not the whole of it.

    The note says the record holds more than is shown, how long the whole is and the offset to read on
    from, so a reader does not take the cut for the record's own. A run_id is named with the offset when
    the next read must name the run the part came from.
    """
    start = min(max(offset if isinstance(offset, int) else 0, 0), len(content))
    end = min(start + RESULT_LENGTH, len(content))
    if not start and end == len(content):
        return content, None
    shown = f"characters {start} to {end}" if start else f"the first {end}"
    pinned = f" and run_id={run_id}" if run_id else ""
    more = f" Read on with offset={end}{pinned}." if end < len(content) else " This is the end of the result."
    return content[start:end], f"The result is long: this is {shown} of {len(content)} characters.{more}"


_KINDS = ("agent", "team", "workflow")

# How long stop_background_run waits to see the run end, so its reply can say it stopped.
_STOP_WAIT_SECONDS = 5.0
_STOP_POLL_SECONDS = 0.25

_ASYNC_ONLY = "Starting a background run needs an asynchronous run. Run the component in the turn instead."

# The most of a sandbox checkout's diff the read tool returns in one call, and the most changed files it
# lists. More is cut, the result says so, and offset reads on from the cut. Together they keep a result
# under the 16,000 characters past which Super Agent is shown only the start of a tool result.
DIFF_LENGTH = 8000
_FILES_LISTED = 50
# The newest runs of a session that are looked through for a saved checkout.
_NEWEST_RUNS: Dict[str, Any] = {"limit": 30, "sort_by": "run_index", "sort_order": "desc", "deserialize": False}
# The longest one git command may take on a restored checkout.
_GIT_SECONDS = 60
# The most repositories of one saved sandbox that are compared.
_REPOSITORIES_READ = 10
_CHANGE = {"A": "added", "M": "modified", "D": "deleted", "T": "type changed"}


class _Unreadable(Exception):
    """Why a sandbox's changes cannot be read: the one sentence the tool returns."""


def _run_data(row: Dict[str, Any]) -> Dict[str, Any]:
    data = row.get("run_data") or {}
    if isinstance(data, str):
        data = json.loads(data)
    return data if isinstance(data, dict) else {}


def _saved_checkout(
    rows: List[Any], agent_id: Any
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """The newest run of a session that saved its checkout, the agent's runs after it, and those before it.

    A sandbox saves its files only when a run completes, so a run that failed, was cancelled or is still
    going has no checkout of its own: the files are as the last completed run left them.
    """
    runs = [row for row in rows if isinstance(row, dict) and row.get("agent_id") == agent_id]
    # Newest first whatever the store returned: a run's place in its session, then its time.
    runs.sort(key=lambda row: (row.get("run_index") or 0, row.get("created_at") or 0), reverse=True)
    for index, row in enumerate(runs):
        sandbox = (_run_data(row).get("metadata") or {}).get("sandbox") or {}
        if str(row.get("status") or "").upper() == "COMPLETED" and isinstance(sandbox.get("checkpoint"), dict):
            return row, runs[:index], runs[index + 1 :]
    return None, runs, []


def _git_layout(checkout: Path, workspace: Path) -> Optional[Tuple[Path, Path]]:
    """The git directory and the shared git directory of a clone or a worktree in a restored workspace.

    A clone holds both in its .git folder. A worktree's .git is a file naming its own directory inside
    the clone it belongs to, which holds the objects and the branches. Both must lie in the workspace,
    and nothing outside it is opened to find out.
    """
    dot = checkout / ".git"
    if dot.is_symlink():
        return None
    if dot.is_dir():
        return dot, dot
    root = workspace.resolve()
    try:
        with dot.open(errors="replace") as stream:
            text = stream.read(4096).strip()
        if not text.startswith("gitdir:"):
            return None
        named = text[len("gitdir:") :].strip()
        # The file names a path inside the sandbox, where the workspace is /workspace.
        gitdir = (
            workspace / named[len("/workspace/") :] if named.startswith("/workspace/") else checkout / named
        ).resolve()
        if not gitdir.is_relative_to(root) or not gitdir.is_dir():
            return None
        with (gitdir / "commondir").open(errors="replace") as stream:
            shared = (gitdir / stream.read(4096).strip()).resolve()
    except (OSError, ValueError):
        return None
    return (gitdir, shared) if shared.is_relative_to(root) and shared.is_dir() else None


# The most of one of git's logs that is read, the most logs of one clone, and the most commits of a history
# that are looked through.
_LOG_BYTES = 4 * 1024 * 1024
_LOGS_READ = 200
_HISTORY_READ = 5000
# The tree git knows as empty, in every repository.
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# What git names an action in its log when it makes a commit in this clone, and does not take one from
# somewhere else. A rebase and a pull name each step in brackets at the end of the action.
_COMMIT_ACTIONS = ("commit", "cherry-pick", "revert", "am")
_COMMIT_STEPS = ("(pick)", "(continue)", "(squash)", "(fixup)", "(reword)", "(edit)", "(merge)", "(amend)")


def _makes_a_commit(action: str, detail: str) -> bool:
    """Whether a log record is of a commit made here. Only git's own action name is read, never a branch
    name or a commit message, which follow it."""
    words = action.split()
    if not words:
        return False
    # A fast-forward moves the branch to a commit made elsewhere, as cherry-pick --ff does.
    if detail.lower().startswith("fast-forward"):
        return False
    if words[0] in _COMMIT_ACTIONS:
        return True
    if words[0] in ("rebase", "pull") and words[-1] in _COMMIT_STEPS:
        return True
    return words[0] in ("merge", "pull") and detail.startswith("Merge made by")


def _log_records(log: Path, inside: Path) -> List[Tuple[str, str, str, str]]:
    """Each record of one of git's logs, oldest first: the commit before, the commit after, git's name for
    the action and what it says after it."""
    records: List[Tuple[str, str, str, str]] = []
    try:
        if not log.resolve().is_relative_to(inside.resolve()):
            return records
        with log.open(errors="replace") as stream:
            lines = stream.read(_LOG_BYTES).splitlines()
    except OSError:
        return records
    for line in lines:
        moved, _, message = line.partition("\t")
        fields = moved.split()
        if len(fields) < 2 or not _is_commit_id(fields[1]):
            continue
        records.append((fields[0], fields[1], *_action(message)))
    return records


def _action(message: str) -> Tuple[str, str]:
    """git's name for the action of a log record, and what it says after it.

    The two are divided by the first colon that a space follows. A pull that names a URL has a colon in
    the action itself, as in ``pull https://github.com/owner/name main: Fast-forward``.
    """
    action, divided, detail = message.partition(": ")
    return (action.strip(), detail.strip()) if divided else (message.strip().rstrip(":"), "")


def _is_commit_id(text: str) -> bool:
    return len(text) == 40 and all(c in "0123456789abcdef" for c in text)


def _head_commit(gitdir: Path, shared: Path) -> Optional[str]:
    """The commit a saved clone is at, read from its files; None for a repository with no commit yet."""
    try:
        head = (gitdir / "HEAD").read_text(errors="replace").strip()
    except OSError:
        return None
    if _is_commit_id(head):
        return head
    if not head.startswith("ref: refs/"):
        return None
    name = head[len("ref: ") :]
    try:
        loose = shared / name
        if loose.resolve().is_relative_to(shared.resolve()) and loose.is_file():
            with loose.open(errors="replace") as stream:
                found = stream.read(64).strip()
            if _is_commit_id(found):
                return found
        with (shared / "packed-refs").open(errors="replace") as stream:
            for line in stream.read(_LOG_BYTES).splitlines():
                commit, _, packed = line.partition(" ")
                if packed == name and _is_commit_id(commit):
                    return commit
    except OSError:
        pass
    return None


@dataclass
class _History:
    """What git's own logs say of a saved clone."""

    # The branch it is on, and the commit it is at.
    branch: Optional[str] = None
    head: Optional[str] = None
    # The commit git clone left the clone at, or None when it was not cloned here.
    cloned_at: Optional[str] = None
    # The commits the agent made in it.
    made_here: Set[str] = field(default_factory=set)
    # Each commit made by amending another, with the commit as it was before.
    amended: Dict[str, str] = field(default_factory=dict)
    # Each finished rebase of the branch it is on: where the branch was before, and what it was moved onto.
    rebases: List[Tuple[str, str]] = field(default_factory=list)

    def before_amends(self, commit: str) -> str:
        """The commit as it was before the agent amended it, however many times."""
        seen = {commit}
        while commit in self.amended and self.amended[commit] not in seen:
            commit = self.amended[commit]
            seen.add(commit)
        return commit


def _own_work_below(parents: Dict[str, List[str]], made: Any) -> Dict[str, bool]:
    """For each commit read, whether one of the agent's commits is among its ancestors. A parent outside
    what was read counts as none."""
    below: Dict[str, bool] = {}
    for start in parents:
        stack = [start]
        while stack:
            commit = stack[-1]
            if commit in below:
                stack.pop()
                continue
            pending = [p for p in parents.get(commit, []) if p in parents and p not in below]
            if pending:
                stack.extend(pending)
                continue
            stack.pop()
            below[commit] = any(made(p) or below.get(p, False) for p in parents.get(commit, []))
    return below


def _started_from(gitdir: Path, shared: Path) -> _History:
    """The branch a saved clone is on, the commit it is at, and what the agent did in it.

    git keeps a log of every commit a branch and a clone moved to, with how: cloned, checked out, pulled,
    or committed here. The commits made here are read from those logs: of this clone, of every branch
    and of every worktree it has, so a commit made in a worktree that is since removed is still known by
    its branch. What the agent changed is compared with the nearest commit in its history that is not
    one of them: after a rebase or a merge that is the upstream commit the work now sits on, and on a
    pull request's branch it is the pull request's own last commit.
    """
    found = _History()
    try:
        head = (gitdir / "HEAD").read_text(errors="replace").strip()
    except OSError:
        return found
    found.branch = head[len("ref: refs/heads/") :] if head.startswith("ref: refs/heads/") else None
    found.head = _head_commit(gitdir, shared)
    own = _log_records(gitdir / "logs" / "HEAD", gitdir)
    found.cloned_at = next((after for _, after, action, _ in own if action.split()[:1] == ["clone"]), None)
    logs = [own, _log_records(shared / "logs" / "HEAD", shared)]
    others: List[Path] = []
    # Each is read when it is there: a clone with no worktree has no folder of them.
    for listed in (
        lambda: [path for path in sorted((shared / "logs" / "refs" / "heads").rglob("*")) if path.is_file()],
        lambda: [path / "logs" / "HEAD" for path in sorted((shared / "worktrees").iterdir())],
    ):
        try:
            others += listed()
        except OSError:
            continue
    logs.extend(_log_records(path, shared) for path in others[:_LOGS_READ])
    for log in logs:
        for before, after, action, detail in log:
            if _makes_a_commit(action, detail):
                found.made_here.add(after)
                if action == "commit (amend)" and _is_commit_id(before):
                    found.amended[after] = before
    # A rebase starts by moving to the commit it rebases onto, and ends by naming the branch it returns to.
    started: Optional[Tuple[str, str]] = None
    for before, after, action, detail in own:
        words = action.split()
        if not words or words[0] not in ("rebase", "pull"):
            continue
        if words[-1] == "(start)" and _is_commit_id(before):
            started = (before, after)
        elif words[-1] == "(abort)":
            started = None
        elif words[-1] == "(finish)" and started is not None:
            if found.branch is None or detail.endswith("refs/heads/" + found.branch):
                found.rebases.append(started)
            started = None
    return found


def _saved_repositories(workspace: Path) -> List[Path]:
    """The clones and worktrees in a restored workspace: the workspace itself when the agent cloned into
    the folder it started in, its own folders and the folders inside them."""
    found: List[Path] = [workspace] if (workspace / ".git").exists() else []
    try:
        first = sorted(item for item in workspace.iterdir() if item.is_dir() and not item.is_symlink())
    except OSError:
        return found
    for folder in first:
        if (folder / ".git").exists():
            found.append(folder)
            continue
        try:
            found.extend(
                item
                for item in sorted(folder.iterdir())
                if item.is_dir() and not item.is_symlink() and (item / ".git").exists()
            )
        except OSError:
            continue
    return found[:_REPOSITORIES_READ]


def _same_repository(wanted: str, entry: Dict[str, Any]) -> bool:
    """Whether a name the caller gave is this repository: its folder, its URL or its owner/name."""
    given = wanted.strip().rstrip("/").removesuffix(".git").casefold()
    url = str(entry.get("repository") or "").rstrip("/").removesuffix(".git").casefold()
    names = {str(entry["path"]).casefold(), str(entry["path"]).split("/")[-1].casefold(), url}
    if url:
        names.add("/".join(url.split("/")[-2:]))
        names.add(url.split("/")[-1])
    return given in names


def _workspace_changes(
    archive: Path,
    recorded: Optional[Dict[str, Any]] = None,
    repository: Optional[str] = None,
    path: Optional[str] = None,
    offset: int = 0,
) -> Dict[str, Any]:
    """What a saved sandbox changed in each of its repositories, and the diff of one of them.

    The archive is restored into a temporary directory on this host and compared there with git, which
    must be installed. Each repository is compared with the nearest commit in its history that the
    agent did not make itself, so everything the agent did counts, committed or not; new files its .gitignore
    excludes do not. ``recorded`` is the URL, branch and commit a session that began with one pinned
    checkout at workspace/repository started from, used for that checkout. git runs on a new repository directory that borrows only the objects
    and the index of the saved clone, so no configuration, hook, filter or diff driver written inside
    the sandbox is read or run. Nothing is written outside the temporary directory, which is removed.

    The diff is of the repository named, else of the only one, else of the only one that changed. With
    several changed and none named, ``selected`` is None and the caller is given the list.
    """
    if shutil.which("git") is None:
        raise _Unreadable("Reading a sandbox's changes needs git on the AgentOS host, and it is not installed.")
    from agno.sandbox.checkpoint import CheckpointArchive
    from agno.sandbox.repository import without_credentials

    with tempfile.TemporaryDirectory(prefix="agno-sandbox-changes-") as scratch:
        root = Path(scratch)
        CheckpointArchive().restore(archive, root / "restored")
        workspace = root / "restored" / "workspace"
        legacy = (root / "restored" / "native" / "repository.json").is_file()
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": scratch,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "LC_ALL": "C",
        }

        def run(command: List[str], output: Optional[Path] = None) -> str:
            try:
                if output is None:
                    done = subprocess.run(command, cwd=scratch, env=env, capture_output=True, timeout=_GIT_SECONDS)
                else:
                    with output.open("wb") as sink:
                        done = subprocess.run(
                            command, cwd=scratch, env=env, stdout=sink, stderr=subprocess.PIPE, timeout=_GIT_SECONDS
                        )
            except subprocess.TimeoutExpired:
                raise _Unreadable(f"Comparing the saved files took over {_GIT_SECONDS} seconds and was stopped.")
            if done.returncode:
                detail = done.stderr.decode("utf-8", errors="replace").strip()[:300]
                raise _Unreadable(f"git could not compare the saved files: {detail or 'no reason given'}")
            return (done.stdout or b"").decode("utf-8", errors="replace") if output is None else ""

        compare = ["diff", "--cached", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color"]
        entries: List[Dict[str, Any]] = []
        commands: Dict[str, Any] = {}
        for number, checkout in enumerate(_saved_repositories(workspace)):
            layout = _git_layout(checkout, workspace)
            if layout is None or not (layout[1] / "objects").is_dir():
                continue
            gitdir, shared = layout
            objects = shared / "objects"
            name = checkout.relative_to(workspace).as_posix()
            entry: Dict[str, Any] = {"path": name}
            try:
                url = run(["git", "config", "--file", str(shared / "config"), "--get", "remote.origin.url"]).strip()
            except _Unreadable:
                url = ""
            if url:
                entry["repository"] = without_credentials(url)
            history = _started_from(gitdir, shared)
            if history.branch:
                entry["branch"] = history.branch
            pinned: Optional[str] = None
            # Only a session that began with one pinned checkout wrote native/repository.json. A new
            # session records its first ready repository too, which must not pin a folder of this name.
            if name == "repository" and recorded is not None and legacy:
                pinned = recorded["commit"]
                entry.setdefault("repository", recorded.get("url"))
                entry.setdefault("branch", recorded.get("branch"))
            # The saved object store must not lead git to objects anywhere else on this host.
            (objects / "info" / "alternates").unlink(missing_ok=True)
            compared = root / f"git-{number}"

            def git(*args: str, output: Optional[Path] = None, _dir: Path = compared, _tree: Path = checkout) -> str:
                prefix = ["git", "--git-dir", str(_dir), "--work-tree", str(_tree), "--literal-pathspecs"]
                return run([*prefix, *args], output)

            try:
                run(["git", "init", "--quiet", "--bare", "--template=", str(compared)])
                (compared / "objects" / "info").mkdir(parents=True, exist_ok=True)
                (compared / "objects" / "info" / "alternates").write_text(str(objects) + "\n")
                # Attachments are staged under the clone's .agno/, which the sandbox keeps out of git too.
                (compared / "info").mkdir(exist_ok=True)
                (compared / "info" / "exclude").write_text("/.agno/\n")
                # A clone of one commit says in this file where its history stops; without it git looks for
                # the commits before.
                shallow = shared / "shallow"
                if shallow.is_file() and not shallow.is_symlink():
                    with shallow.open(errors="replace") as stream:
                        ends = set(stream.read(_LOG_BYTES).split())
                    # A commit amended from one of these stops in the same place.
                    grown = True
                    while grown:
                        more = {new for new, old in history.amended.items() if old in ends} - ends
                        grown = bool(more)
                        ends |= more
                    (compared / "shallow").write_text("".join(f"{end}\n" for end in sorted(ends) if _is_commit_id(end)))
                commit: Optional[str] = pinned
                if pinned is not None:
                    try:
                        git("cat-file", "-e", pinned + "^{commit}")
                    except _Unreadable:
                        raise _Unreadable(
                            f"The saved files do not hold commit {pinned[:12]}, the one this clone started from."
                        )
                elif history.head is None and history.cloned_at is not None:
                    # A branch with no commit yet, such as an orphan branch: its files came with the clone, so
                    # it is compared with the commit the clone started at.
                    try:
                        git("cat-file", "-e", history.cloned_at + "^{commit}")
                        commit = history.cloned_at
                    except _Unreadable:
                        pass
                elif history.head is not None:
                    # The nearest commit in the history of where the clone is now that the agent did not make,
                    # and that has none of the agent's commits below it: a commit pulled on top of the agent's
                    # work must not hide it. A commit the agent amended is compared with that commit as it was
                    # before. A history git cannot read leaves the repository not compared, with git's reason.
                    walked = [
                        entry_line.split()
                        for entry_line in git(
                            "rev-list", "--parents", f"--max-count={_HISTORY_READ}", history.head
                        ).splitlines()
                    ]
                    parents = {listed[0]: listed[1:] for listed in walked if listed}
                    # An amend the agent made is its work here, even of a commit it did not make; the base
                    # below stays that commit as it was before.
                    own_below = _own_work_below(
                        parents, lambda c: c in history.made_here or history.before_amends(c) in history.made_here
                    )
                    for listed in walked:
                        candidate = listed[0]
                        original = history.before_amends(candidate)
                        if original not in history.made_here and not own_below[candidate]:
                            try:
                                git("cat-file", "-e", original + "^{commit}")
                            except _Unreadable:
                                continue
                            commit = original
                            break
                    # A rebase of commits the agent did not make leaves no commit to compare them with.
                    for tip, onto in history.rebases:
                        try:
                            replayed = git("rev-list", f"--max-count={_HISTORY_READ}", tip, "^" + onto).split()
                        except _Unreadable:
                            continue
                        if any(moved not in history.made_here for moved in replayed):
                            entry["rebased_others"] = True
                            break
                    # A merge can bring in two lines of others' work, and one commit cannot be the base of
                    # both: any commit since the base that the agent did not make is in the diff too.
                    if commit is not None and not entry.get("rebased_others"):
                        try:
                            since = git("rev-list", f"--max-count={_HISTORY_READ}", history.head, "^" + commit).split()
                        except _Unreadable:
                            since = []
                        # A commit the agent made, also by amending another, is its own work.
                        if any(
                            other not in history.made_here and history.before_amends(other) not in history.made_here
                            for other in since
                        ):
                            entry["merged_others"] = True
                # With every commit made here, or none yet, the agent's work is the whole repository.
                base = commit or _EMPTY_TREE
                # The new repository's index starts as a copy of the saved clone's, so git tracks here what it
                # tracked in the sandbox. A tracked file that .gitignore also matches, or a submodule the sandbox
                # never fetched, is not taken for a deleted one; a file the agent removed from git is deleted
                # although it is still on disk; a file it added past .gitignore is added. The index then takes the
                # clone as it is; the saved clone is not written.
                index = gitdir / "index"
                if index.is_file() and not index.is_symlink():
                    shutil.copyfile(index, compared / "index")
                else:
                    git("read-tree", base)
                git("add", "--all")
                files: Dict[str, Dict[str, Any]] = {}
                for line in git(*compare, "--raw", "--numstat", base).splitlines():
                    if line.startswith(":"):
                        meta, _, changed = line.partition("\t")
                        files[changed] = {"path": changed, "change": _CHANGE.get(meta.split()[-1][:1], "changed")}
                    elif line.count("\t") >= 2:
                        added, removed, changed = line.split("\t", 2)
                        item = files.setdefault(changed, {"path": changed, "change": "changed"})
                        if added.isdigit() and removed.isdigit():
                            item.update(lines_added=int(added), lines_removed=int(removed))
                        else:
                            item["binary"] = True
                entry.update(base_commit=commit, changed=len(files))
                commands[name] = (git, base, list(files.values()))
            except _Unreadable as error:
                entry["error"] = str(error)
            entries.append(entry)
        if not entries:
            raise _Unreadable("The saved sandbox holds no git repository: the agent cloned none, or removed it.")
        selected: Optional[Dict[str, Any]] = None
        if repository:
            selected = next((entry for entry in entries if _same_repository(repository, entry)), None)
            if selected is None:
                names = ", ".join(entry["path"] for entry in entries)
                raise _Unreadable(f"The saved sandbox holds no repository named {repository}. It holds: {names}.")
        elif len(entries) == 1:
            selected = entries[0]
        else:
            changed_entries = [entry for entry in entries if entry.get("changed")]
            if len(changed_entries) == 1:
                selected = changed_entries[0]
            elif not changed_entries:
                selected = next((entry for entry in entries if "error" not in entry), entries[0])
        result: Dict[str, Any] = {"repositories": entries, "selected": selected}
        if selected is None:
            return result
        if selected["path"] not in commands:
            raise _Unreadable(f"{selected['path']}: {selected['error']}")
        git, commit, changed_files = commands[selected["path"]]
        patch = root / "patch"
        git(*compare, commit, *(["--", path] if path else []), output=patch)
        with patch.open(encoding="utf-8", errors="replace") as stream:
            # Where the returned part starts: offset, or the end of a diff that is shorter than it.
            start = 0
            while start < offset and (chunk := stream.read(min(offset - start, 1 << 20))):
                start += len(chunk)
            diff = stream.read(DIFF_LENGTH)
            length = start + len(diff) + sum(len(chunk) for chunk in iter(lambda: stream.read(1 << 20), ""))
        result.update(files=changed_files, diff=diff, diff_offset=start, diff_length=length)
        return result


def _requested_from(run_context: Any, team: Any) -> Dict[str, Any]:
    """The conversation a background run reports to: the chat's session, run, team and user ids, and
    whether its client shows a finished-work report."""
    from agno.run.background import turn_from_run_route

    conversation = {
        "session_id": getattr(run_context, "session_id", None),
        "run_id": getattr(run_context, "run_id", None),
        "team_id": getattr(team, "id", None),
        "user_id": getattr(run_context, "user_id", None),
    }
    ids: Dict[str, Any] = {key: item for key, item in conversation.items() if isinstance(item, str)}
    return {**ids, "reports_shown": turn_from_run_route.get()}


class BackgroundRunTools(StudioRunnerTools):
    """StudioRunnerTools for Super Agent, with start_background_run, check_background_run and stop_background_run.

    With sandbox_changes on, read_sandbox_changes is added: only an AgentOS with a sandbox has a
    checkout to read.
    """

    def __init__(self, agent_os: Any, sandbox_changes: bool = False, **kwargs: Any):
        super().__init__(**kwargs)
        self._agent_os: ReferenceType[Any] = ref(agent_os)
        # Sessions a run tool of this toolkit is entering or running in, in the turn or as a start. Two
        # calls of one model step run at once, and neither is in the linked work yet.
        self._entering: Set[str] = set()
        self._entering_lock = Lock()
        self.register(self.start_background_run)
        self.register(self.astart_background_run, name="start_background_run")
        self.register(self.check_background_run)
        self.register(self.acheck_background_run, name="check_background_run")
        self.register(self.stop_background_run)
        self.register(self.astop_background_run, name="stop_background_run")
        if sandbox_changes:
            self.register(self.read_sandbox_changes)
            self.register(self.aread_sandbox_changes, name="read_sandbox_changes")

    # ------------------------------------------------------------------
    # Start
    # ------------------------------------------------------------------

    def _app(self) -> Any:
        return getattr(self._agent_os(), "_manager_app", None)

    def _run_stores(self, db_id: Any) -> List[Any]:
        """The databases that may store a component's runs, or the OS database when none is served.

        AgentOS groups its databases by id, and two handles on one database with different run tables
        share an id, so a run is looked for in each.
        """
        agent_os = self._agent_os()
        stores = (getattr(agent_os, "dbs", None) or {}).get(db_id) if db_id else None
        fallback = getattr(agent_os, "db", None)
        return list(stores) if stores else ([fallback] if fallback is not None else [])

    def _person(
        self, run_context: Any, app: Any, operation: str = "start background runs"
    ) -> Tuple[Any, Optional[str]]:
        """The chatting person's authority and identity. Raises PermissionError for every other caller."""
        from agno.os.auth import _authorization_enforced
        from agno.os.manager.company_tasks import _user_isolation
        from agno.tools.company import _authority, _identity, _require_human_creation

        _require_human_creation(run_context, operation)
        authority, user_id = _authority(run_context), _identity(run_context)
        agent_os = self._agent_os()
        enforced = bool(getattr(agent_os, "authorization", None)) or _authorization_enforced(app)
        if (authority is None and enforced) or (_user_isolation(agent_os) and not user_id):
            raise PermissionError(f"A signed-in person is required to {operation}")
        return authority, user_id

    def _resolve(self, component_type: str, component_id: str, actor: Optional[str]) -> Any:
        find = {"agent": self._agent_for_run, "team": self._team_for_run, "workflow": self._workflow_for_run}
        return find[component_type](component_id, actor=actor)

    @staticmethod
    def _going(run_context: Any, session_id: str) -> List[Dict[str, Any]]:
        """This conversation's background runs in that session that have not been seen to end."""
        return [
            entry
            for entry in _entries(run_context)
            if entry.get("kind") == "run" and not entry.get("ended") and entry.get("session_id") == session_id
        ]

    def _held_by(self, run_context: Any, entry: Dict[str, Any], row: Any) -> Optional[str]:
        """The refusal for a session a listed run still holds, or None.

        Only runs this conversation started in the background are counted, read from the store: a run
        in the turn ends with its turn, and a run the server lost is stored as running for ever.
        """
        row = stored_run(entry, row, run_context)
        if row is None or row is _UNREAD or not run_holds_session(entry, row):
            return None
        name = entry.get("name") or entry.get("component_id")
        if run_state(entry, row) == "UNKNOWN":
            return (
                f"Not started: the state of {name}'s background run {entry['id']} is unknown. It was started "
                "without the durable queue on another server process. Its session takes one run at a time, "
                "and is free again an hour after that run started."
            )
        return (
            f"Not started: {name} still has background run {entry['id']} going in this conversation, "
            "and its session takes one run at a time. Wait for it to end."
        )

    def _reserve(self, session_id: str, name: str) -> Optional[str]:
        """Take the session for one run tool call, or say that another call of this turn has it."""
        with self._entering_lock:
            if session_id in self._entering:
                return f"Not started: another run of {name} is being started in this conversation right now."
            self._entering.add(session_id)
        return None

    def _release(self, session_id: Optional[str]) -> None:
        if session_id is not None:
            with self._entering_lock:
                self._entering.discard(session_id)

    def _session_of(self, kind: str, identifier: str, run_context: Any) -> Tuple[Optional[str], str]:
        """The session a run of that component enters from this conversation, and the component's name.

        The component is found the way the run tools find it, so an id, a display name or a slug names
        the same session. One that does not resolve gives no session: the run tool reports why.
        """
        find = {"agent": self._find_agent, "team": self._find_team, "workflow": self._find_workflow}[kind]
        try:
            component = find(identifier, for_dispatch=True, actor=getattr(run_context, "user_id", None))
        except Exception:
            return None, identifier
        if component is None:
            return None, identifier
        component_id = getattr(component, "id", None) or identifier
        return self._sub_session_id(run_context, kind, component_id), getattr(component, "name", None) or component_id

    def _entered(self, session_id: str, name: str, refusal: Optional[str], error: Optional[BaseException]) -> Any:
        """Keep the reservation only for a run that goes ahead. A read of the store that failed or was
        cancelled must give the session back, or the component stays closed to the conversation."""
        if refusal is None and error is None:
            return session_id, None
        self._release(session_id)
        if error is not None and not isinstance(error, Exception):
            raise error
        if error is not None:
            refusal = (
                f"Not started: could not check whether {name} has a run going: {str(error) or type(error).__name__}"
            )
        return None, json.dumps({"error": refusal})

    def _enter(self, kind: str, identifier: str, run_context: Any) -> Tuple[Optional[str], Optional[str]]:
        """Reserve the session of a run in the turn. Returns the session to release, or a refusal."""
        session_id, name = self._session_of(kind, identifier, run_context)
        if session_id is None:
            return None, None
        refusal = self._reserve(session_id, name)
        if refusal is not None:
            return None, json.dumps({"error": refusal})
        error: Optional[BaseException] = None
        try:
            for entry in self._going(run_context, session_id):
                row = get_stored_run(self._run_stores(entry.get("db_id")), entry["id"])
                refusal = self._held_by(run_context, entry, row)
                if refusal is not None:
                    break
        except BaseException as exc:
            error = exc
        return self._entered(session_id, name, refusal, error)

    async def _aenter(self, kind: str, identifier: str, run_context: Any) -> Tuple[Optional[str], Optional[str]]:
        session_id, name = await asyncio.to_thread(self._session_of, kind, identifier, run_context)
        if session_id is None:
            return None, None
        refusal = self._reserve(session_id, name)
        if refusal is not None:
            return None, json.dumps({"error": refusal})
        error: Optional[BaseException] = None
        try:
            refusal = await self._aheld(run_context, session_id)
        except BaseException as exc:
            error = exc
        return self._entered(session_id, name, refusal, error)

    async def _aheld(self, run_context: Any, session_id: str) -> Optional[str]:
        for entry in self._going(run_context, session_id):
            row = await aget_stored_run(self._run_stores(entry.get("db_id")), entry["id"])
            refusal = self._held_by(run_context, entry, row)
            if refusal is not None:
                return refusal
        return None

    # The run tools of the turn. Each holds its component's session while it runs, and is refused
    # while a background run of that component is going: both enter the same session.

    @requires_permission()
    def run_agent(self, agent_id: str, message: str, _agno_run_context=None, _agno_agent=None, _agno_team=None) -> str:
        session_id, refusal = self._enter("agent", agent_id, _agno_run_context)
        if refusal is not None:
            return refusal
        try:
            return super().run_agent(
                agent_id, message, _agno_run_context=_agno_run_context, _agno_agent=_agno_agent, _agno_team=_agno_team
            )
        finally:
            self._release(session_id)

    @requires_permission()
    def run_team(self, team_id: str, message: str, _agno_run_context=None, _agno_agent=None, _agno_team=None) -> str:
        session_id, refusal = self._enter("team", team_id, _agno_run_context)
        if refusal is not None:
            return refusal
        try:
            return super().run_team(
                team_id, message, _agno_run_context=_agno_run_context, _agno_agent=_agno_agent, _agno_team=_agno_team
            )
        finally:
            self._release(session_id)

    @requires_permission()
    def run_workflow(
        self, workflow_id: str, message: str, _agno_run_context=None, _agno_agent=None, _agno_team=None
    ) -> str:
        session_id, refusal = self._enter("workflow", workflow_id, _agno_run_context)
        if refusal is not None:
            return refusal
        try:
            return super().run_workflow(
                workflow_id,
                message,
                _agno_run_context=_agno_run_context,
                _agno_agent=_agno_agent,
                _agno_team=_agno_team,
            )
        finally:
            self._release(session_id)

    async def _voice_dispatch(
        self, kind: str, identifier: str, message: str, context: Any, agent: Any, team: Any
    ) -> Optional[str]:
        current = voice_turn_progress.get()
        if current is None or current[0] != getattr(context, "run_id", None):
            return None

        # Submit through the same authenticated route used by start_background_run.
        # Neither the server task nor a queued job should retain the peer's callbacks.
        token = voice_turn_progress.set(None)
        try:
            receipt = await self.astart_background_run(
                kind, identifier, message, _agno_run_context=context, _agno_agent=agent, _agno_team=team
            )
        finally:
            voice_turn_progress.reset(token)
        start = json.loads(receipt)
        if not start.get("started"):
            return receipt

        # The call owns only this wait. A disconnect cancels it, leaving the accepted
        # job and its linked-work receipt available to the next turn.
        clock = asyncio.get_running_loop().time
        began = clock()
        next_update = 8.0
        while clock() - began < 90:
            await asyncio.sleep(1.0 if clock() - began < 10 else 2.0)
            result = await self.acheck_background_run(start["run_id"], _agno_run_context=context)
            status = json.loads(result).get("status")
            if status not in _RUN_LIVE:
                return result if status else receipt
            elapsed = clock() - began
            if elapsed >= next_update and status in ("RUNNING", "PENDING"):
                next_update = elapsed + 30
                await current[1](
                    "The work is queued." if status == "PENDING" else f"The {kind} is still working on your request."
                )
        return receipt

    @requires_permission()
    async def arun_agent(
        self, agent_id: str, message: str, _agno_run_context=None, _agno_agent=None, _agno_team=None
    ) -> str:
        result = await self._voice_dispatch("agent", agent_id, message, _agno_run_context, _agno_agent, _agno_team)
        if result is not None:
            return result
        session_id, refusal = await self._aenter("agent", agent_id, _agno_run_context)
        if refusal is not None:
            return refusal
        try:
            return await super().arun_agent(
                agent_id, message, _agno_run_context=_agno_run_context, _agno_agent=_agno_agent, _agno_team=_agno_team
            )
        finally:
            self._release(session_id)

    @requires_permission()
    async def arun_team(
        self, team_id: str, message: str, _agno_run_context=None, _agno_agent=None, _agno_team=None
    ) -> str:
        result = await self._voice_dispatch("team", team_id, message, _agno_run_context, _agno_agent, _agno_team)
        if result is not None:
            return result
        session_id, refusal = await self._aenter("team", team_id, _agno_run_context)
        if refusal is not None:
            return refusal
        try:
            return await super().arun_team(
                team_id, message, _agno_run_context=_agno_run_context, _agno_agent=_agno_agent, _agno_team=_agno_team
            )
        finally:
            self._release(session_id)

    @requires_permission()
    async def arun_workflow(
        self, workflow_id: str, message: str, _agno_run_context=None, _agno_agent=None, _agno_team=None
    ) -> str:
        result = await self._voice_dispatch(
            "workflow", workflow_id, message, _agno_run_context, _agno_agent, _agno_team
        )
        if result is not None:
            return result
        session_id, refusal = await self._aenter("workflow", workflow_id, _agno_run_context)
        if refusal is not None:
            return refusal
        try:
            return await super().arun_workflow(
                workflow_id,
                message,
                _agno_run_context=_agno_run_context,
                _agno_agent=_agno_agent,
                _agno_team=_agno_team,
            )
        finally:
            self._release(session_id)

    async def _aget_run(self, entry: Dict[str, Any]) -> Any:
        return await aget_stored_run(self._run_stores(entry.get("db_id")), entry["id"])

    @requires_permission()
    def start_background_run(
        self,
        component_type: str,
        component_id: str,
        message: str,
        _agno_run_context: Optional[Any] = None,
        _agno_agent: Optional[Any] = None,
        _agno_team: Optional[Any] = None,
    ) -> str:
        """Start an agent, team or workflow run in the background and return at once with a receipt.

        Args:
            component_type (str): agent, team or workflow.
            component_id (str): Id of the component to run (a display name or its slug also resolves).
            message (str): The message to send.
        """
        return json.dumps({"error": _ASYNC_ONLY})

    @requires_permission()
    async def astart_background_run(
        self,
        component_type: str,
        component_id: str,
        message: str,
        _agno_run_context: Optional[Any] = None,
        _agno_agent: Optional[Any] = None,
        _agno_team: Optional[Any] = None,
    ) -> str:
        """Start an agent, team or workflow run in the background and return at once with a receipt.

        Use it when the person says not to wait, or the work is long. The run goes on in its own
        session while this conversation continues: the turn does not end, so start each run the
        person asked for, then answer. The result is a receipt, not the work: the run is not
        finished. check_background_run reads its state, and its result once it has one. A later run of the same component from this conversation continues
        the same session, so a follow-up is another run of it. A component with a run still going
        here is refused until that run ends, in the turn and in the background.

        Args:
            component_type (str): agent, team or workflow.
            component_id (str): Id of the component to run (a display name or its slug also resolves).
            message (str): The message to send.

        Returns:
            str: JSON object with 'started', 'component_type', 'component_id', 'name', 'run_id',
                'session_id', 'status' and a 'note', or an 'error' saying why it did not start.
        """
        kind = str(component_type or "").strip().lower()
        if kind not in _KINDS or not getattr(self, f"enable_{kind}s"):
            return json.dumps({"error": f"component_type must be one of: {', '.join(_KINDS)}"})
        app = self._app()
        if app is None:
            return json.dumps({"error": "Background runs need a running AgentOS. Run the component in the turn."})
        run_context = _agno_run_context
        if not getattr(run_context, "session_id", None):
            return json.dumps({"error": "A background run belongs to a conversation, and this run has none."})
        actor = getattr(run_context, "user_id", None)
        try:
            authority, _ = self._person(run_context, app)
            # The same order as a run in the turn: depth, resolution with its refusals, permission, cycle.
            inherited, depth = self._inherited_dispatch_state(run_context)
            self._require_dispatch_budget(depth, kind, component_id)
            if inherited or depth:
                # A run another component started has no conversation with the person to report to.
                return json.dumps({"error": "Not started: only a conversation with the person starts background runs."})
            component = await asyncio.to_thread(self._resolve, kind, component_id, actor)
            if component is None:
                missing = await asyncio.to_thread(self._not_found_message, kind, component_id, actor=actor)
                return json.dumps({"error": missing})
            resolved_id = getattr(component, "id", None) or component_id
            if resolved_id in RESERVED_MANAGER_IDS or resolved_id == getattr(_agno_team, "id", None):
                return json.dumps({"error": "Super Agent does not run itself in the background."})
            if authority is not None:
                await authority.arequire(f"{kind}s", "run", resolved_id)
            running = self._dedup([*inherited, *self._caller_tokens(_agno_agent, _agno_team)])
            target = self._require_no_cycle(running, inherited, kind, resolved_id)
            user_id = self._caller_user_id(run_context, component)
        except (StudioRunnerError, PermissionError) as exc:
            return json.dumps({"error": f"Not started: {exc}"})
        except Exception as exc:
            logger.exception(f"Failed to resolve {kind}")
            return json.dumps({"error": f"Failed to resolve {kind} '{component_id}': {str(exc) or type(exc).__name__}"})

        session_id = self._sub_session_id(run_context, kind, resolved_id)
        assert session_id is not None  # the caller has a session
        name = getattr(component, "name", None) or resolved_id
        taken = self._reserve(session_id, name)
        if taken is not None:
            return json.dumps({"error": taken})
        try:
            held = await self._aheld(run_context, session_id)
            if held is not None:
                return json.dumps({"error": held})
            metadata = self._outgoing_metadata(run_context, running, depth, target)
            metadata[REQUESTED_FROM_METADATA_KEY] = _requested_from(run_context, _agno_team)
            run = {"component_type": kind, "component_id": resolved_id, "name": name, "session_id": session_id}
            shown = linked_work._delivers(getattr(_agno_team, "model", None))
            return await self._start(app, authority, run_context, component, run, message, user_id, metadata, shown)
        except Exception as exc:
            logger.exception(f"Failed to start {kind} in the background")
            return json.dumps({"error": f"Not started: {str(exc) or type(exc).__name__}"})
        finally:
            self._release(session_id)

    async def _start(
        self,
        app: Any,
        authority: Any,
        run_context: Any,
        component: Any,
        run: Dict[str, Any],
        message: str,
        user_id: Optional[str],
        metadata: Dict[str, Any],
        shown: bool,
    ) -> str:
        """Enter the component's run route with background on, and record the run it accepted.

        shown says whether Super Agent's model is sent the linked-work block: the receipt must not
        promise a state it will not be shown.
        """
        from agno.os.utils import enter_run_route

        response = await enter_run_route(
            app,
            # The authority Super Agent's tools run under, as a run in the turn carries it: the person's
            # permissions are checked on the component's own tools too.
            authority,
            "POST",
            f"/{run['component_type']}s/{quote(run['component_id'], safe='')}/runs",
            owner=user_id,
            form={
                "message": message,
                "stream": "false",
                "background": "true",
                "session_id": run["session_id"],
                **({"user_id": user_id} if user_id is not None else {}),
            },
            run_metadata=metadata,
        )
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 202 or not isinstance(body, dict) or not isinstance(body.get("run_id"), str):
            detail = body.get("detail") if isinstance(body, dict) else None
            return json.dumps({"error": f"Not started: {detail or 'the run was refused'}"})
        status = str(body.get("status") or "PENDING")
        run = {
            **run,
            "id": body["run_id"],
            "session_id": body.get("session_id") or run["session_id"],
            "db_id": getattr(getattr(component, "db", None), "id", None),
            "durable": False,
        }
        # The run is accepted: it is listed before anything else is awaited, so a turn cancelled or a
        # queue that cannot be asked leaves no run going that the conversation does not know.
        link_run(run_context, run, status)
        worker = getattr(app.state, "queue_worker", None)
        try:
            durable = worker is not None and await worker.store.get_job(run["id"]) is not None
        except Exception:
            # Unconfirmed, it is not called durable.
            durable = False
        entry = run_entry(run_context, run["id"])
        if durable and entry is not None:
            entry["durable"] = True
        note = "Started, not finished. check_background_run reads its state and, once it has ended, its result."
        if shown:
            note = "Started, not finished. Its state is shown to you each turn; check_background_run reads its result."
        if not durable:
            note += " It runs in the server's memory: if the server restarts before it ends, the run is lost."
        return json.dumps(
            {
                "started": True,
                "component_type": run["component_type"],
                "component_id": run["component_id"],
                "name": run["name"],
                "run_id": run["id"],
                "session_id": run["session_id"],
                "status": status,
                "note": note,
            }
        )

    # ------------------------------------------------------------------
    # Check
    # ------------------------------------------------------------------

    def _checked(self, run_context: Any, run_id: str, row: Any, offset: int = 0) -> str:
        """What check_background_run returns for a listed run and its stored row."""
        from agno.db.utils import deserialize_run

        entry = run_entry(run_context, run_id)
        assert entry is not None
        row = stored_run(entry, row, run_context)
        if row is None or row is _UNREAD:
            return json.dumps({"error": f"Run {run_id} is not a run you started in this conversation."})
        status = run_state(entry, row)
        kind, component_id = entry["component_type"], entry["component_id"]
        if status not in _RUN_LIVE:
            # Its end is read here, so the next turn does not report it as a change.
            read_run(run_context, entry, status)
        if status in _RUN_LIVE or status == "LOST":
            # Nothing a run wrote before it ended is its result.
            payload: Dict[str, Any] = {
                f"{kind}_id": component_id,
                "run_id": run_id,
                "session_id": row.get("session_id"),
                "status": status,
            }
        else:
            run_output = deserialize_run(row.get("run_type"), row["run_data"])
            payload = json.loads(self._run_payload(f"{kind}_id", component_id, run_output))
            payload["status"] = status
            if status == "COMPLETED" and entry.get("slack_thread_ts"):
                # A late stop also records the status, but only a check returns the completed result.
                entry["result_read_in"] = run_context.run_id
        payload["meaning"] = RUN_STATUS_MEANING.get(status, status.lower())
        if status == "CANCELLED" and entry.get("stopped"):
            # The person asked for this here. It is not a failure.
            payload["meaning"] = "stopped on the person's request"
        content = payload.get("content")
        if isinstance(content, str):
            payload["content"], note = result_part(content, offset)
            if note:
                payload["note"] = note
        # Written as it is. Escaped, a part in Russian or Chinese is five or six times as long, which is
        # over the size at which Super Agent's tool results are stored away and shown as a preview.
        return json.dumps(payload, ensure_ascii=False, default=str)

    def _check_refusal(self, run_context: Any, run_id: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        entry = run_entry(run_context, run_id)
        if entry is None:
            return None, json.dumps(
                {"error": f"Run {run_id} was not started from this conversation. Only runs started here can be read."}
            )
        return entry, None

    @requires_permission()
    def check_background_run(self, run_id: str, offset: int = 0, _agno_run_context: Optional[Any] = None) -> str:
        """Read a run this conversation started in the background: its status, and its result when it has one.

        A PAUSED run waits for a person: the result carries what it asks for. It is resumed through
        the platform, never by running the component again.

        A long result comes in parts: 'note' says how much was returned and the offset to read on from.
        Read the rest before you report on a result whose end you have not seen.

        Args:
            run_id (str): The run id from the start_background_run receipt.
            offset (int): Where in the result to start, in characters. 0 reads from the start.

        Returns:
            str: JSON object with the component id, 'run_id', 'session_id', 'status', 'meaning' and,
                once the run has ended, 'content'; 'requirements' when it is paused.
        """
        from agno.tools.company import _authority

        entry, refusal = self._check_refusal(_agno_run_context, run_id)
        if entry is None:
            return str(refusal)
        try:
            authority = _authority(_agno_run_context)
            if authority is not None:
                authority.require(f"{entry.get('component_type')}s", "run", entry.get("component_id"))
            stores = self._run_stores(entry.get("db_id"))
            if not stores or all(isinstance(store, AsyncBaseDb) for store in stores):
                return json.dumps({"error": "Reading this run needs an asynchronous run."})
            row = get_stored_run(stores, run_id)
            if row is _UNREAD:
                return json.dumps({"error": "Reading this run needs an asynchronous run."})
            return self._checked(_agno_run_context, run_id, row, offset)
        except PermissionError as exc:
            return json.dumps({"error": f"Cannot read the run: {exc}"})
        except Exception as exc:
            logger.exception("Failed to read a background run")
            return json.dumps({"error": f"Cannot read the run: {str(exc) or type(exc).__name__}"})

    @requires_permission()
    async def acheck_background_run(self, run_id: str, offset: int = 0, _agno_run_context: Optional[Any] = None) -> str:
        """Read a run this conversation started in the background: its status, and its result when it has one.

        A PAUSED run waits for a person: the result carries what it asks for. It is resumed through
        the platform, never by running the component again.

        A long result comes in parts: 'note' says how much was returned and the offset to read on from.
        Read the rest before you report on a result whose end you have not seen.

        Args:
            run_id (str): The run id from the start_background_run receipt.
            offset (int): Where in the result to start, in characters. 0 reads from the start.

        Returns:
            str: JSON object with the component id, 'run_id', 'session_id', 'status', 'meaning' and,
                once the run has ended, 'content'; 'requirements' when it is paused.
        """
        from agno.tools.company import _authority

        entry, refusal = self._check_refusal(_agno_run_context, run_id)
        if entry is None:
            return str(refusal)
        try:
            authority = _authority(_agno_run_context)
            if authority is not None:
                await authority.arequire(f"{entry.get('component_type')}s", "run", entry.get("component_id"))
            return self._checked(_agno_run_context, run_id, await self._aget_run(entry), offset)
        except PermissionError as exc:
            return json.dumps({"error": f"Cannot read the run: {exc}"})
        except Exception as exc:
            logger.exception("Failed to read a background run")
            return json.dumps({"error": f"Cannot read the run: {str(exc) or type(exc).__name__}"})

    # ------------------------------------------------------------------
    # Stop
    # ------------------------------------------------------------------

    @requires_permission()
    def stop_background_run(self, run_id: str, _agno_run_context: Optional[Any] = None) -> str:
        """Stop a run this conversation started in the background.

        Args:
            run_id (str): The run id from the start_background_run receipt.
        """
        return json.dumps({"error": "Stopping a background run needs an asynchronous run."})

    @requires_permission()
    async def astop_background_run(self, run_id: str, _agno_run_context: Optional[Any] = None) -> str:
        """Stop a run this conversation started in the background. It does not pause: the person's
        request is the decision.

        Call it when the person asks to stop or cancel a background run, also one you started by
        mistake. The run ends at its next step, cancelled, and that is the person's doing, not a
        failure: say it was stopped. A run that has already ended is left as it is. For a Company
        Task use cancel_company_task instead.

        Args:
            run_id (str): The run id from the start_background_run receipt.

        Returns:
            str: JSON object with 'stopped', the component id, 'run_id', 'status' and a 'note', or an
                'error' saying why it was not stopped.
        """
        from agno.os.utils import enter_run_route

        run_context = _agno_run_context
        entry = run_entry(run_context, run_id)
        if entry is None:
            return json.dumps(
                {"error": f"Run {run_id} was not started from this conversation. Only runs started here are stopped."}
            )
        app = self._app()
        if app is None:
            return json.dumps({"error": "Stopping a background run needs a running AgentOS."})
        kind, component_id = entry.get("component_type"), entry.get("component_id")
        try:
            authority, _ = self._person(run_context, app, "stop background runs")
            if authority is not None:
                await authority.arequire(f"{kind}s", "run", component_id)
            row = stored_run(entry, await self._aget_run(entry), run_context)
            if row is None or row is _UNREAD:
                return json.dumps({"error": f"Run {run_id} is not a run you started in this conversation."})
            status = run_state(entry, row)
            payload: Dict[str, Any] = {f"{kind}_id": component_id, "run_id": run_id}
            if status in _RUN_ENDED:
                read_run(run_context, entry, status)
                words = RUN_STATUS_MEANING.get(status, status.lower())
                return json.dumps(
                    {**payload, "stopped": False, "status": status, "note": f"It had already ended: {words}."}
                )
            response = await enter_run_route(
                app,
                authority,
                "POST",
                f"/{kind}s/{quote(str(component_id), safe='')}/runs/{quote(run_id, safe='')}/cancel",
                # The run's own session and its owner, as the start recorded them.
                owner=row.get("user_id"),
                session_id=row.get("session_id"),
            )
            if response.status_code >= 300:
                try:
                    detail = response.json().get("detail")
                except ValueError:
                    detail = None
                return json.dumps({"error": f"Not stopped: {detail or 'the run refused to stop'}"})
            # This conversation asked for the end, so it is not reported back to it as finished work.
            entry["stopped"] = True
            waited = 0.0
            while waited < _STOP_WAIT_SECONDS:
                row = stored_run(entry, await self._aget_run(entry), run_context)
                status = run_state(entry, row) if isinstance(row, dict) else status
                if status in _RUN_ENDED:
                    break
                await asyncio.sleep(_STOP_POLL_SECONDS)
                waited += _STOP_POLL_SECONDS
            if status in _RUN_ENDED:
                read_run(run_context, entry, status)
            if status == "PAUSED":
                # A paused run executes nothing, so it meets no next step at which to stop. The durable
                # queue ends it with its ticket. Without the queue it stays paused, and that is said.
                entry.pop("stopped", None)
                return json.dumps(
                    {
                        **payload,
                        "stopped": False,
                        "status": status,
                        "note": "Not stopped: it is paused for a person and stays paused. It ends when the "
                        "person answers or declines what it asks.",
                    }
                )
            if status == "CANCELLED":
                note = "Stopped on the person's request."
            elif status in _RUN_ENDED:
                note = f"It ended before the stop reached it: {RUN_STATUS_MEANING.get(status, status.lower())}."
            else:
                note = "Told to stop. It ends at its next step: its state is read with check_background_run."
            return json.dumps(
                {**payload, "stopped": status not in ("COMPLETED", "ERROR"), "status": status, "note": note}
            )
        except PermissionError as exc:
            return json.dumps({"error": f"Not stopped: {exc}"})
        except Exception as exc:
            logger.exception("Failed to stop a background run")
            return json.dumps({"error": f"Not stopped: {str(exc) or type(exc).__name__}"})

    # ------------------------------------------------------------------
    # Sandbox changes
    # ------------------------------------------------------------------

    def _conversation_agent(self, agent_id: str, run_context: Any) -> Tuple[Any, str, str]:
        """The agent named, its id, and the session this conversation's runs of it enter."""
        actor = getattr(run_context, "user_id", None)
        try:
            agent = self._find_agent(agent_id, for_dispatch=True, actor=actor)
        except StudioRunnerError as exc:
            raise _Unreadable(str(exc))
        if agent is None:
            raise _Unreadable(self._not_found_message("agent", agent_id, actor=actor))
        resolved_id = getattr(agent, "id", None) or agent_id
        session_id = self._sub_session_id(run_context, "agent", resolved_id)
        if session_id is None:
            raise _Unreadable("Only a conversation reads what an agent it ran changed, and this run has none.")
        return agent, resolved_id, session_id

    async def _atask_agent(self, task_id: str, run_context: Any) -> Tuple[Any, Any, str]:
        """A Task's executor, the database its runs are stored in, and the Task's session.

        The Task is read under the same permission as its status.
        """
        from fastapi import HTTPException

        from agno.os.routers.company.runs import _TaskStarter
        from agno.tools.company import _authority

        agent_os = self._agent_os()
        if agent_os is None or getattr(agent_os, "_company_db", None) is None:
            raise _Unreadable("Company is not running here, so there is no Task to read.")
        authority = _authority(run_context)
        if authority is not None:
            await authority.arequire("tasks", "read")
        starter = _TaskStarter(agent_os)
        try:
            value = await starter.task(task_id)
            if value.get("executor_type") != "agent" or not value.get("executor_id"):
                raise _Unreadable("This Task's executor is not an agent that works in a sandbox: no checkout to read.")
            agent = starter.executor(value)
            self._sandboxed(agent)
            if not value.get("job_id") or not value.get("session_id"):
                raise _Unreadable("This Task has not run yet, so its sandbox has saved no checkout.")
            return agent, starter.run_database(value), value["session_id"]
        except HTTPException as exc:
            raise _Unreadable(f"Cannot read the Task: {exc.detail}")
        except ValueError as exc:
            raise _Unreadable(f"Cannot read the Task's run: {exc}")

    @staticmethod
    def _sandboxed(agent: Any) -> str:
        """The agent's name. Raises when it does not work in a sandbox."""
        from agno.company.sandbox import _is_sandboxed

        name = getattr(agent, "name", None) or getattr(agent, "id", None) or "The agent"
        if not _is_sandboxed(agent):
            raise _Unreadable(f"{name} does not work in a sandbox, so it has no checkout of its own to read.")
        return name

    @staticmethod
    def _saved_run(
        rows: Any, agent: Any, user_id: Optional[str], where: str
    ) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], List[Any], List[Any]]:
        """The run whose saved checkout is read, the pin its sandbox recorded, and the runs after and before it."""
        name = getattr(agent, "name", None) or agent.get_id()
        found = rows[0] if isinstance(rows, tuple) else rows
        # A conversation reads its own person's runs only.
        mine = [
            row for row in found or [] if user_id is None or (isinstance(row, dict) and row.get("user_id") == user_id)
        ]
        row, later, earlier = _saved_checkout(mine, agent.get_id())
        if row is None and later:
            status = str(later[0].get("status") or "unknown").lower()
            unsaved = ((_run_data(later[0]).get("metadata") or {}).get("sandbox") or {}).get("unsaved")
            if status == "completed" and isinstance(unsaved, str):
                # The run finished and its files were over a limit, so there is nothing saved to compare.
                why = unsaved.split(" The next message", 1)[0]
                raise _Unreadable(f"{name}'s latest run {where} completed, but its changes cannot be read. {why}")
            raise _Unreadable(
                f"{name} has no completed run {where}: its latest run is {status}. A sandbox saves its "
                "checkout only when a run completes, so there are no changes to read yet."
            )
        if row is None:
            raise _Unreadable(f"{name} has not run {where}, so there are no changes to read.")
        repository = ((_run_data(row).get("metadata") or {}).get("sandbox") or {}).get("repository") or {}
        commit = repository.get("commit")
        # The commit is passed to git, and the run recorded it from inside the sandbox.
        if not isinstance(commit, str) or len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
            return row, None, later, earlier
        return row, repository, later, earlier

    @staticmethod
    def _changes(
        agent: Any,
        row: Dict[str, Any],
        later: List[Any],
        earlier: List[Any],
        changes: Dict[str, Any],
        path: Optional[str],
        task_id: Any,
    ) -> str:
        """What read_sandbox_changes returns. Everything left out is said in the note, before the diff."""
        run_id = row.get("run_id")
        entries, selected = changes["repositories"], changes["selected"]
        payload: Dict[str, Any] = {
            **({"task_id": task_id} if task_id else {}),
            "agent_id": agent.get_id(),
            "run_id": run_id,
            "session_id": row.get("session_id"),
        }
        if len(entries) > 1:
            # Every repository in the sandbox, with how many files each changed.
            payload["repositories"] = entries
        notes: List[str] = []
        if later:
            status = str(later[0].get("status") or "unknown").lower()
            notes.append(
                f"A later run ({later[0].get('run_id')}) is {status} and saved no checkout: these are the files "
                f"as run {run_id} left them."
            )
        if selected is None:
            names = ", ".join(
                f"{entry['path']} ({entry['changed']} files)" for entry in entries if entry.get("changed")
            )
            notes.append(
                f"Several repositories changed: {names}. Call again with repository set to one of them to "
                "read its changed files and diff."
            )
            payload["note"] = " ".join(notes)
            return json.dumps(payload, ensure_ascii=False, default=str)
        payload.update(
            repository=selected.get("repository"),
            path=selected["path"],
            branch=selected.get("branch"),
            base_commit=selected.get("base_commit"),
            read_from=(
                "The files the sandbox saved when this run completed, compared with base_commit, the nearest "
                "commit in this repository's history that the agent did not make itself. Committed and "
                "uncommitted changes both count."
                if selected.get("base_commit")
                else "The files the sandbox saved when this run completed. Every commit in this repository "
                "was made in the sandbox, so all of it is the agent's work. Committed and uncommitted changes "
                "both count."
            ),
        )
        files, diff, length = changes["files"], changes["diff"], changes["diff_length"]
        # The part of the whole diff this result holds.
        start = changes["diff_offset"]
        end = start + len(diff)
        # What is said of the other repositories comes from what each of them was found to be.
        others = [entry for entry in entries if entry is not selected]
        changed = [entry for entry in others if entry.get("changed")]
        unread = [entry for entry in others if "error" in entry]
        if changed:
            names = ", ".join(f"{entry['path']} ({entry['changed']} files)" for entry in changed)
            notes.append(
                f"This is {selected['path']}. Other repositories in the sandbox changed too: {names}. Call again "
                "with repository set to one of them to read it."
            )
        elif others and files and not unread:
            notes.append(
                f"Only {selected['path']} changed: the other repositories in the sandbox are as they were cloned."
            )
        elif others and not unread:
            notes.append(f"No repository in the sandbox changed. This is {selected['path']}.")
        if unread:
            names = ", ".join(f"{entry['path']} ({entry['error']})" for entry in unread)
            notes.append(f"Not compared: {names}")
        # A sandbox is kept for the whole session, and base_commit moves only when the agent changes branch.
        # So after an earlier run the diff is the session's, and says nothing of which run changed what.
        if not files and earlier:
            notes.append(
                "No file differs from base_commit, the nearest commit in this repository's history that the "
                "agent did not make itself."
            )
        elif not files:
            notes.append("No file differs from base_commit: this agent changed nothing in its checkout.")
        elif earlier:
            notes.append(
                f"Run {run_id} is not the first run of this session: the diff is everything changed in the "
                f"session since base_commit, not only what run {run_id} changed."
            )
        if files and selected.get("rebased_others"):
            notes.append(
                "The agent rebased this branch, and some of the commits on it were not its own. Their changes may "
                "be in this diff too: it is everything on the branch since base_commit, which can be more than "
                "the agent wrote."
            )
        if files and selected.get("merged_others"):
            notes.append(
                "Commits that were not the agent's own came onto this branch with its work, by a merge or a pull. "
                "Their changes may be in this diff too: it is everything on the branch since base_commit, which "
                "can be more than the agent wrote."
            )
        if files and path and not length:
            notes.append(f"{path} is not among the changed files.")
        if len(files) > _FILES_LISTED:
            notes.append(
                f"changed_files shows the first {_FILES_LISTED} of {len(files)} changed files: "
                f"{len(files) - _FILES_LISTED} more are not listed."
            )
        if length > end:
            shown = f"characters {start} to {end}" if start else f"the first {end}"
            if path:
                again = f"Call again with the same path and offset={end} to read on from there."
            else:
                again = f"Call again with offset={end} to read on from there, or with path to read one file's diff."
            # Said only when it is so: a long list of files is cut too, and says that itself.
            listed = " changed_files lists every changed file." if len(files) <= _FILES_LISTED else ""
            notes.append(
                f"The diff is cut. It shows {shown} of {length} characters: {length - end} more are not shown, "
                f"so this is not the whole change. {again}{listed}"
            )
            diff += (
                f"\n[The diff is cut here: {length - end} more characters are not shown. Read on with offset={end}.]"
            )
        elif start and diff:
            notes.append(f"This is the rest of the diff, from character {start} of {length}.")
        elif start and length:
            notes.append(f"Nothing is left to read at offset {start}: the diff is {length} characters long.")
        payload["changed_files"] = files[:_FILES_LISTED]
        if notes:
            payload["note"] = " ".join(notes)
        payload["diff"] = diff
        return json.dumps(payload, ensure_ascii=False, default=str)

    @staticmethod
    def _changes_error(exc: BaseException, run_id: Any = None) -> str:
        from agno.sandbox.checkpoint import CheckpointObjectNotFound

        if isinstance(exc, _Unreadable):
            return json.dumps({"error": str(exc)})
        if isinstance(exc, CheckpointObjectNotFound):
            return json.dumps(
                {
                    "error": f"The checkout saved by run {run_id} is no longer in checkpoint storage, so its "
                    "changes cannot be read. A sandbox keeps the checkouts of its last few runs only."
                }
            )
        if not isinstance(exc, PermissionError):
            logger.exception("Failed to read sandbox changes")
        return json.dumps({"error": f"Cannot read the changes: {str(exc) or type(exc).__name__}"})

    @requires_permission()
    def read_sandbox_changes(
        self,
        task_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        repository: Optional[str] = None,
        path: Optional[str] = None,
        offset: Optional[int] = None,
        _agno_run_context: Optional[Any] = None,
    ) -> str:
        """Read what an agent that works in a sandbox changed in its repositories: the changed files and the diff.

        Args:
            task_id (Optional[str]): A Company Task a sandboxed agent executed.
            agent_id (Optional[str]): A sandboxed agent this conversation ran (a display name also resolves).
            repository (Optional[str]): One repository in the sandbox, by folder, owner/name or URL.
            path (Optional[str]): One changed file, to read only its diff.
            offset (Optional[int]): Characters of the diff to skip, to read on from where a cut diff stopped.
        """
        from agno.tools.company import _authority

        run_id = None
        try:
            if bool(task_id) == bool(agent_id):
                return json.dumps({"error": "Give a task_id or an agent_id, one of the two."})
            if task_id:
                return json.dumps({"error": "Reading a Task's sandbox needs an asynchronous run."})
            agent, resolved_id, session_id = self._conversation_agent(str(agent_id), _agno_run_context)
            authority = _authority(_agno_run_context)
            if authority is not None:
                authority.require("agents", "run", resolved_id)
            self._sandboxed(agent)
            db = getattr(agent, "db", None)
            if db is None or isinstance(db, AsyncBaseDb):
                return json.dumps({"error": "Reading this agent's sandbox needs an asynchronous run."})
            rows = db.get_runs(session_id=session_id, **_NEWEST_RUNS)
            user_id = getattr(_agno_run_context, "user_id", None)
            row, commit, later, earlier = self._saved_run(rows, agent, user_id, "in this conversation")
            run_id = row["run_id"]
            with agent.open_run_checkpoint(run_id) as archive:
                changes = _workspace_changes(
                    archive, commit, repository or None, path or None, max(0, int(offset or 0))
                )
            return self._changes(agent, row, later, earlier, changes, path or None, None)
        except Exception as exc:
            return self._changes_error(exc, run_id)

    @requires_permission()
    async def aread_sandbox_changes(
        self,
        task_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        repository: Optional[str] = None,
        path: Optional[str] = None,
        offset: Optional[int] = None,
        _agno_run_context: Optional[Any] = None,
    ) -> str:
        """Read what an agent that works in a sandbox changed in its repositories: the changed files and the diff.

        A sandboxed agent edits its own clones of repositories, which read_file does not read. Use
        this to check or quote what it changed. It reads the files the sandbox saved when the agent's
        last completed run ended, and compares each repository with the nearest commit in its history
        that the agent did not make itself, so it still works after the sandbox is gone, and it shows nothing
        of a run that failed or is still going. When the agent ran more than once in the session, the
        diff holds every run's changes on that branch, not only the last run's. It only reads. Give
        exactly one of task_id and agent_id.

        Args:
            task_id (Optional[str]): A Company Task a sandboxed agent executed.
            agent_id (Optional[str]): A sandboxed agent this conversation ran, in the turn or in the
                background (a display name also resolves).
            repository (Optional[str]): One repository in the sandbox, by its folder, its owner/name or
                its URL. Leave it out to read the only repository, or the only one that changed; when
                several changed, the result lists them and you call again with one.
            path (Optional[str]): One changed file, to read only its diff. Leave it out for every change.
            offset (Optional[int]): Characters of the diff to skip, to read on from where a cut diff
                stopped: the result of a cut diff names the offset to give. Leave it out to read from the start.

        Returns:
            str: JSON object with the 'repository', its 'branch' and 'base_commit', 'changed_files'
                (every changed file), 'diff' and the 'run_id' that was read; 'repositories' when the
                sandbox holds more than one; a 'note' when the diff is cut, holds earlier runs' changes
                or is empty; or an 'error' saying why the changes cannot be read.
        """
        from agno.tools.company import _authority

        run_id = None
        try:
            if bool(task_id) == bool(agent_id):
                return json.dumps({"error": "Give a task_id or an agent_id, one of the two."})
            user_id = None
            if task_id:
                agent, db, session_id = await self._atask_agent(str(task_id), _agno_run_context)
                where = "for this Task"
            else:
                agent, resolved_id, session_id = await asyncio.to_thread(
                    self._conversation_agent, str(agent_id), _agno_run_context
                )
                authority = _authority(_agno_run_context)
                if authority is not None:
                    await authority.arequire("agents", "run", resolved_id)
                self._sandboxed(agent)
                db, where = getattr(agent, "db", None), "in this conversation"
                user_id = getattr(_agno_run_context, "user_id", None)
            if db is None:
                raise _Unreadable("This agent stores no runs, so there is no saved checkout to read.")
            if isinstance(db, AsyncBaseDb):
                rows = await db.get_runs(session_id=session_id, **_NEWEST_RUNS)
            else:
                rows = await asyncio.to_thread(lambda: db.get_runs(session_id=session_id, **_NEWEST_RUNS))
            row, commit, later, earlier = self._saved_run(rows, agent, user_id, where)
            run_id = row["run_id"]
            async with agent.aopen_run_checkpoint(run_id) as archive:
                changes = await asyncio.to_thread(
                    _workspace_changes, archive, commit, repository or None, path or None, max(0, int(offset or 0))
                )
            return self._changes(agent, row, later, earlier, changes, path or None, task_id or None)
        except Exception as exc:
            return self._changes_error(exc, run_id)


# The model is shown the base tools' descriptions: the guard adds nothing to what they say.
for _name in ("run_agent", "run_team", "run_workflow", "arun_agent", "arun_team", "arun_workflow"):
    getattr(BackgroundRunTools, _name).__doc__ = getattr(StudioRunnerTools, _name).__doc__
# A synchronous run is told the same about the tool as an asynchronous one.
BackgroundRunTools.read_sandbox_changes.__doc__ = BackgroundRunTools.aread_sandbox_changes.__doc__
