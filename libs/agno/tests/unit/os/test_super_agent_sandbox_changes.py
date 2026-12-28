"""Super Agent reads what an agent changed in its sandbox checkout, from the checkout the sandbox saved."""

import asyncio
import json
import re
import shutil
import subprocess
from dataclasses import asdict

import pytest

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.offload.store import DEFAULT_THRESHOLD_CHARS
from agno.os import AgentOS, OSManager
from agno.os.authz.provider import AuthorizationContext
from agno.os.authz.scope_provider import ScopeAuthorizationProvider
from agno.os.manager import background_runs
from agno.os.manager.background_runs import DIFF_LENGTH, BackgroundRunTools
from agno.os.manager.finished_work import READ_TOOLS
from agno.os.manager.prompts import SANDBOX_CHANGES_INSTRUCTIONS
from agno.registry import Registry
from agno.run import RunContext
from agno.run.authorization import RunAuthorization, authorization_scope
from agno.sandbox import Repository, Sandbox
from agno.sandbox.checkpoint import CheckpointArchive, FileCheckpointStore
from agno.tools.studio_runner import StudioRunnerTools
from tests.unit.os.test_mini_agent_tasks import ScriptedModel

pytestmark = [
    pytest.mark.usefixtures("unavailable_manager_docs"),
    pytest.mark.skipif(shutil.which("git") is None, reason="the reader compares a checkout with git"),
]

URL = "postgresql+psycopg://ai:ai@localhost:1/ai"
REPOSITORY = Repository(url="https://github.com/acme/platform", branch="main")
SETTINGS = 'def default_model():\n    """Fresh model instance per agent."""\n    return "gpt"\n'
modes = pytest.mark.parametrize("mode", ["sync", "async"])


class GoneSandbox(Sandbox):
    """A sandbox whose computer is gone: every call that would reach one fails. It keeps its checkpoints."""

    def __init__(self, checkpoints):
        self.checkpoints = checkpoints
        self.network = "isolated"

    async def acreate(self, session_id, *, agent_id=None, generation=1, env=None):
        raise AssertionError("reading the changes must not create a sandbox")

    async def afind(self, session_id, **kwargs):
        raise AssertionError("reading the changes must not look for a sandbox")

    async def aget(self, provider_ref):
        raise AssertionError("reading the changes must not look for a sandbox")

    async def aexec(self, handle, argv, **kwargs):
        raise AssertionError("reading the changes must not run anything in a sandbox")

    async def aresume(self, handle):
        raise AssertionError("reading the changes must not resume a sandbox")

    async def astop(self, handle):
        raise AssertionError("reading the changes must not stop a sandbox")

    async def adestroy(self, handle):
        raise AssertionError("reading the changes must not remove a sandbox")


def git(directory, *args):
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=directory,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


class Saved:
    """The checkouts a sandbox saved: a real repository, captured into a real checkpoint store."""

    def __init__(self, tmp_path):
        self.root = tmp_path
        self.checkout = tmp_path / "live" / "workspace" / "repository"
        self.checkout.mkdir(parents=True)
        (tmp_path / "live" / "native").mkdir()
        (self.checkout / "app").mkdir()
        (self.checkout / "app" / "settings.py").write_text(SETTINGS)
        (self.checkout / "README.md").write_text("# Platform\n")
        (self.checkout / ".gitignore").write_text("build/\n")
        git(self.checkout, "init", "--quiet")
        git(self.checkout, "add", "--all")
        git(self.checkout, "commit", "--quiet", "-m", "base")
        self.commit = git(self.checkout, "rev-parse", "HEAD")
        # A session that began with one pinned checkout, as the older runtime wrote it.
        (tmp_path / "live" / "native" / "repository.json").write_text(
            json.dumps({"url": REPOSITORY.url, "branch": REPOSITORY.branch, "commit": self.commit})
        )
        self.store = FileCheckpointStore(tmp_path / "objects")
        self.captures = 0

    def capture(self):
        """Save the checkout as a completed turn does, and return the reference a run row records."""
        self.captures += 1
        archive = self.root / f"checkpoint-{self.captures}.tar"
        live = self.root / "live"
        CheckpointArchive().capture(
            {"workspace": live / "workspace", "native": live / "native"}, archive, state={"binding": "b"}
        )
        return self.store.put(archive)

    def row(self, reference=None, *, run_id="run-1", session="", status="COMPLETED", user="alice", index=1, **pin):
        sandbox = {"repository": {"url": REPOSITORY.url, "branch": REPOSITORY.branch, "commit": self.commit, **pin}}
        if reference is not None:
            sandbox["checkpoint"] = asdict(reference)
        return {
            "run_id": run_id,
            "agent_id": "engineer",
            "session_id": session,
            "user_id": user,
            "status": status,
            "run_index": index,
            "created_at": index,
            "run_data": {"run_id": run_id, "status": status, "metadata": {"sandbox": sandbox}},
        }


@pytest.fixture
def saved(tmp_path):
    return Saved(tmp_path)


def database(monkeypatch, rows):
    """The engineer's database, holding these run rows. Nothing connects."""
    db = PostgresDb(db_url=URL)
    asked = []

    def get_runs(session_id=None, **kwargs):
        asked.append(session_id)
        return [row for row in rows if row["session_id"] == session_id], len(rows)

    monkeypatch.setattr(db, "get_runs", get_runs)
    monkeypatch.setattr(db, "get_run", lambda run_id, deserialize=True: next(r for r in rows if r["run_id"] == run_id))
    db.asked = asked
    return db


def person(scopes=("agents:engineer:run", "tasks:read"), user="alice", session="chat"):
    authority = RunAuthorization(
        ScopeAuthorizationProvider(),
        AuthorizationContext(principal_id=user, scopes=list(scopes), claims={"sub": user}),
    )
    return RunContext(run_id="chat-run", session_id=session, user_id=user, authorization=authority, session_state={})


class Reader:
    """Super Agent's run tools over one sandboxed engineer and the run rows a test gives it."""

    def __init__(self, monkeypatch, saved, company=None):
        self.rows: list = []
        self.db = database(monkeypatch, self.rows)
        self.engineer = ClaudeAgent(
            id="engineer", name="Engineer", db=self.db, sandbox=GoneSandbox(saved.store), repository=REPOSITORY
        )
        self.writer = Agent(id="writer", name="Writer", model=ScriptedModel())
        self.os = type("OS", (), {"dbs": {}, "db": None, "_company_db": company, "registry": None})()
        self.tools = BackgroundRunTools(self.os, sandbox_changes=True, include_agents=[self.engineer, self.writer])

    def session(self, run_context):
        return StudioRunnerTools._sub_session_id(run_context, "agent", "engineer")

    def read(self, run_context, mode="async", **arguments):
        with authorization_scope(lambda: run_context.authorization):
            if mode == "sync":
                return json.loads(self.tools.read_sandbox_changes(**arguments, _agno_run_context=run_context))
            return json.loads(asyncio.run(self.tools.aread_sandbox_changes(**arguments, _agno_run_context=run_context)))


@pytest.fixture
def reader(monkeypatch, saved):
    return Reader(monkeypatch, saved)


def edit(saved):
    """What an engineer left: one line changed and committed, one more uncommitted, a new file, an ignored one."""
    settings = saved.checkout / "app" / "settings.py"
    settings.write_text(SETTINGS.replace("Fresh model instance per agent.", "Return the gpt model."))
    git(saved.checkout, "commit", "--quiet", "-am", "docstring")
    (saved.checkout / "README.md").write_text("# Platform\n\nReviewed.\n")
    (saved.checkout / "notes.txt").write_text("a new file\n")
    (saved.checkout / "build").mkdir()
    (saved.checkout / "build" / "out.bin").write_text("ignored\n")


# ----------------------------------------------------------------- the diff


@modes
def test_the_changed_files_and_the_diff_are_read_from_the_saved_checkout(reader, saved, mode):
    edit(saved)
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result
    assert {entry["path"]: entry["change"] for entry in result["changed_files"]} == {
        "README.md": "modified",
        "app/settings.py": "modified",
        "notes.txt": "added",
    }
    assert result["changed_files"][0] == {
        "path": "README.md",
        "change": "modified",
        "lines_added": 2,
        "lines_removed": 0,
    }
    # Committed and uncommitted changes and a new file are all in the diff; an ignored file is not.
    assert '+    """Return the gpt model."""' in result["diff"]
    assert '-    """Fresh model instance per agent."""' in result["diff"]
    assert "+Reviewed." in result["diff"] and "+a new file" in result["diff"]
    assert "out.bin" not in result["diff"]
    assert result["base_commit"] == saved.commit and result["run_id"] == "run-1"
    assert result["repository"] == REPOSITORY.url and result["agent_id"] == "engineer"
    assert "note" not in result
    # The session read is the one this conversation's runs of the engineer enter, and no other.
    assert reader.db.asked == [reader.session(run_context)]


@modes
def test_what_git_tracks_is_not_reported_deleted(reader, saved, mode):
    """A tracked file that .gitignore also matches, and a submodule the sandbox never fetched, are unchanged."""
    (saved.checkout / "build").mkdir()
    (saved.checkout / "build" / "kept.bin").write_text("tracked although build/ is ignored\n")
    (saved.checkout / ".gitmodules").write_text(
        '[submodule "vendor/lib"]\n\tpath = vendor/lib\n\turl = https://github.com/acme/lib\n'
    )
    (saved.checkout / "vendor" / "lib").mkdir(parents=True)
    git(saved.checkout, "add", "--force", "build/kept.bin", ".gitmodules")
    git(saved.checkout, "update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",vendor/lib")
    git(saved.checkout, "commit", "--quiet", "-m", "a tracked ignored file and a submodule")
    saved.commit = git(saved.checkout, "rev-parse", "HEAD")
    assert git(saved.checkout, "status", "--short") == ""
    run_context = person()
    session = reader.session(run_context)
    reader.rows.append(saved.row(saved.capture(), session=session))
    clean = reader.read(run_context, mode, agent_id="engineer")
    assert clean["changed_files"] == [] and clean["diff"] == ""
    assert clean["note"] == "No file differs from base_commit: this agent changed nothing in its checkout."
    # A change to the tracked file is still a change, and a new ignored file still is not.
    (saved.checkout / "build" / "kept.bin").write_text("changed\n")
    (saved.checkout / "build" / "out.bin").write_text("ignored\n")
    reader.rows.append(saved.row(saved.capture(), run_id="run-2", session=session, index=2))
    changed = reader.read(run_context, mode, agent_id="engineer")
    assert [(entry["path"], entry["change"]) for entry in changed["changed_files"]] == [("build/kept.bin", "modified")]
    assert "out.bin" not in changed["diff"]


@modes
def test_a_second_run_says_the_diff_holds_the_first_runs_changes(reader, saved, mode):
    """A session keeps one checkout, compared with the commit it started from whichever run is read."""
    edit(saved)
    run_context = person()
    session = reader.session(run_context)
    reader.rows.append(saved.row(saved.capture(), session=session))
    assert "note" not in reader.read(run_context, mode, agent_id="engineer")
    # The second run is asked only to report, and changes nothing.
    reader.rows.append(saved.row(saved.capture(), run_id="run-2", session=session, index=2))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["run_id"] == "run-2" and "+Reviewed." in result["diff"]
    assert result["note"] == (
        "Run run-2 is not the first run of this session: the diff is everything changed in the session since "
        "base_commit, not only what run run-2 changed."
    )


@modes
def test_a_run_that_undid_an_earlier_runs_change_is_not_said_to_have_changed_nothing(reader, saved, mode):
    edit(saved)
    run_context = person()
    session = reader.session(run_context)
    reader.rows.append(saved.row(saved.capture(), session=session))
    # The second run is asked to undo the first, and does.
    git(saved.checkout, "reset", "--quiet", "--hard", saved.commit)
    git(saved.checkout, "clean", "--quiet", "-fdx")
    reader.rows.append(saved.row(saved.capture(), run_id="run-2", session=session, index=2))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["run_id"] == "run-2" and result["changed_files"] == [] and result["diff"] == ""
    assert result["note"] == (
        "No file differs from base_commit, the nearest commit in this repository's history that the agent did "
        "not make itself."
    )


@modes
def test_a_first_run_that_failed_is_not_said_to_have_changed_anything(reader, saved, mode):
    run_context = person()
    session = reader.session(run_context)
    reader.rows.append(saved.row(None, session=session, status="ERROR"))
    edit(saved)
    reader.rows.append(saved.row(saved.capture(), run_id="run-2", session=session, index=2))
    note = reader.read(run_context, mode, agent_id="engineer")["note"]
    assert note.startswith("Run run-2 is not the first run of this session: the diff is everything changed in")
    assert "earlier run" not in note


@modes
def test_what_the_agent_removed_from_git_or_added_past_gitignore_is_reported_as_git_does(reader, saved, mode):
    """git tracks in the comparison what it tracked in the sandbox, whatever is on disk and in .gitignore."""
    (saved.checkout / "dist").mkdir()
    (saved.checkout / "dist" / "bundle.js").write_text("built\n")
    (saved.checkout / "local.env").write_text("KEY=placeholder\n")
    git(saved.checkout, "add", "--all")
    git(saved.checkout, "commit", "--quiet", "-m", "a built file and a local file, both tracked")
    saved.commit = git(saved.checkout, "rev-parse", "HEAD")
    # The engineer stops tracking both, committed for one and not for the other, and both stay on disk.
    git(saved.checkout, "rm", "--quiet", "-r", "--cached", "dist")
    (saved.checkout / ".gitignore").write_text("build/\ndist/\nlocal.env\n")
    git(saved.checkout, "commit", "--quiet", "-am", "stop tracking dist/")
    git(saved.checkout, "rm", "--quiet", "--cached", "local.env")
    (saved.checkout / "local.env").write_text("KEY=a-value-of-this-machine\n")
    # And adds a file .gitignore excludes, on purpose.
    (saved.checkout / "build").mkdir()
    (saved.checkout / "build" / "README.md").write_text("why build/ exists\n")
    git(saved.checkout, "add", "--force", "build/README.md")
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert {entry["path"]: entry["change"] for entry in result["changed_files"]} == {
        ".gitignore": "modified",
        "build/README.md": "added",
        "dist/bundle.js": "deleted",
        "local.env": "deleted",
    }
    # What is on disk in a file git no longer tracks is not in the diff.
    assert "a-value-of-this-machine" not in result["diff"]


@modes
def test_a_display_name_names_the_agent(reader, saved, mode):
    edit(saved)
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    assert reader.read(run_context, mode, agent_id="Engineer")["run_id"] == "run-1"


@modes
def test_no_changes_is_said_plainly(reader, saved, mode):
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["changed_files"] == [] and result["diff"] == ""
    assert result["note"] == "No file differs from base_commit: this agent changed nothing in its checkout."


@modes
def test_a_cut_diff_says_how_much_is_missing(reader, saved, mode):
    edit(saved)
    (saved.checkout / "big.txt").write_text("".join(f"line {number}\n" for number in range(3000)))
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    result = reader.read(run_context, mode, agent_id="engineer")
    # The whole diff holds each of the 3000 added lines, about 34,000 characters.
    length = int(re.search(r"of (\d+) characters", result["note"]).group(1))
    assert length > 30000
    missing = length - DIFF_LENGTH
    assert result["note"] == (
        f"The diff is cut. It shows the first {DIFF_LENGTH} of {length} characters: {missing} more are not "
        f"shown, so this is not the whole change. Call again with offset={DIFF_LENGTH} to read on from there, "
        "or with path to read one file's diff. changed_files lists every changed file."
    )
    marker = f"\n[The diff is cut here: {missing} more characters are not shown. Read on with offset={DIFF_LENGTH}.]"
    assert result["diff"].endswith(marker) and len(result["diff"]) == DIFF_LENGTH + len(marker)
    assert result["diff"].startswith("diff --git a/README.md b/README.md")
    # A cut result is still short enough to be shown to Super Agent whole, not as a preview.
    assert len(json.dumps(result)) < DEFAULT_THRESHOLD_CHARS
    # The note comes before the diff, and the list of files is whole whatever was cut.
    assert list(result).index("note") < list(result).index("diff")
    assert {entry["path"] for entry in result["changed_files"]} == {
        "README.md",
        "app/settings.py",
        "big.txt",
        "notes.txt",
    }
    # One file's diff is read by its path.
    one = reader.read(run_context, mode, agent_id="engineer", path="notes.txt")
    assert "+a new file" in one["diff"] and "big.txt" not in one["diff"] and "note" not in one
    other = reader.read(run_context, mode, agent_id="engineer", path="app/missing.py")
    assert other["diff"] == "" and other["note"] == "app/missing.py is not among the changed files."


@modes
def test_a_long_list_of_files_is_cut_and_says_so(reader, saved, mode, monkeypatch):
    monkeypatch.setattr(background_runs, "_FILES_LISTED", 2)
    edit(saved)
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert len(result["changed_files"]) == 2
    assert "changed_files shows the first 2 of 3 changed files: 1 more are not listed." in result["note"]


@modes
def test_a_cut_list_of_files_is_not_called_whole(reader, saved, mode, monkeypatch):
    monkeypatch.setattr(background_runs, "_FILES_LISTED", 2)
    edit(saved)
    (saved.checkout / "big.txt").write_text("".join(f"line {number}\n" for number in range(3000)))
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    note = reader.read(run_context, mode, agent_id="engineer")["note"]
    assert "2 more are not listed." in note and "The diff is cut." in note
    assert "lists every changed file" not in note


@modes
def test_a_file_longer_than_one_result_is_read_to_its_end(reader, saved, mode):
    """One file's diff can be longer than a result holds: offset reads on from where the last result stopped."""
    functions = [f"def handler_{number}():\n    return {number}\n\n" for number in range(400)]
    (saved.checkout / "handlers.py").write_text("".join(functions))
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    first = reader.read(run_context, mode, agent_id="engineer", path="handlers.py")
    length = int(re.search(r"of (\d+) characters", first["note"]).group(1))
    assert length > DIFF_LENGTH
    assert f"Call again with the same path and offset={DIFF_LENGTH} to read on from there." in first["note"]
    assert "+def handler_399():" not in first["diff"]
    # Every result names the offset of the next one, and the last one says it is the last.
    parts, offset, result = [], 0, first
    while True:
        cut = re.search(
            r"\n\[The diff is cut here: \d+ more characters are not shown\. Read on with offset=(\d+)\.\]$",
            result["diff"],
        )
        if cut is None:
            parts.append(result["diff"])
            break
        parts.append(result["diff"][: cut.start()])
        assert int(cut.group(1)) == offset + DIFF_LENGTH
        assert f"It shows characters {offset} to {offset + DIFF_LENGTH} of {length}" in result["note"] or offset == 0
        offset = int(cut.group(1))
        result = reader.read(run_context, mode, agent_id="engineer", path="handlers.py", offset=offset)
    assert len(parts) > 1 and result["note"] == f"This is the rest of the diff, from character {offset} of {length}."
    whole = "".join(parts)
    assert len(whole) == length
    assert all(f"+def handler_{number}():" in whole for number in range(400))
    # Past the end there is nothing, and that is said.
    past = reader.read(run_context, mode, agent_id="engineer", path="handlers.py", offset=length + 500)
    assert past["diff"] == ""
    assert past["note"] == f"Nothing is left to read at offset {length}: the diff is {length} characters long."


# ----------------------------------------------------------------- the sandbox is gone


@modes
def test_the_read_never_reaches_the_sandbox(reader, saved, mode):
    """Every compute call of the test sandbox fails, as for a sandbox that was removed: the read still answers."""
    edit(saved)
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    assert "+Reviewed." in reader.read(run_context, mode, agent_id="engineer")["diff"]


@modes
def test_a_saved_checkout_that_is_gone_too_is_said_plainly(reader, saved, mode):
    edit(saved)
    run_context = person()
    reference = saved.capture()
    reader.rows.append(saved.row(reference, session=reader.session(run_context)))
    saved.store.delete(reference)
    assert reader.read(run_context, mode, agent_id="engineer") == {
        "error": "The checkout saved by run run-1 is no longer in checkpoint storage, so its changes cannot be "
        "read. A sandbox keeps the checkouts of its last few runs only."
    }


@modes
def test_a_later_run_that_did_not_complete_is_named(reader, saved, mode):
    edit(saved)
    run_context = person()
    session = reader.session(run_context)
    reader.rows.append(saved.row(saved.capture(), session=session))
    reader.rows.append(saved.row(None, run_id="run-2", session=session, status="ERROR", index=2))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["run_id"] == "run-1" and "+Reviewed." in result["diff"]
    assert result["note"] == (
        "A later run (run-2) is error and saved no checkout: these are the files as run run-1 left them."
    )


@modes
def test_the_newest_saved_checkout_is_the_one_read(reader, saved, mode):
    run_context = person()
    session = reader.session(run_context)
    reader.rows.append(saved.row(saved.capture(), session=session))
    edit(saved)
    reader.rows.append(saved.row(saved.capture(), run_id="run-2", session=session, index=2))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["run_id"] == "run-2" and "+Reviewed." in result["diff"]
    # The only note is that an earlier run's changes are in the diff too: nothing is said of a later run.
    assert result["note"].startswith("Run run-2 is not the first run of this session") and "later" not in result["note"]


@modes
def test_a_run_that_never_completed_has_nothing_to_read(reader, saved, mode):
    run_context = person()
    reader.rows.append(saved.row(None, session=reader.session(run_context), status="RUNNING"))
    assert reader.read(run_context, mode, agent_id="engineer") == {
        "error": "Engineer has no completed run in this conversation: its latest run is running. A sandbox "
        "saves its checkout only when a run completes, so there are no changes to read yet."
    }
    reader.rows.clear()
    assert reader.read(run_context, mode, agent_id="engineer") == {
        "error": "Engineer has not run in this conversation, so there are no changes to read."
    }


# ----------------------------------------------------------------- whose work is read


@modes
def test_another_conversation_and_another_person_read_nothing(reader, saved, mode):
    edit(saved)
    alice = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(alice)))
    nothing = {"error": "Engineer has not run in this conversation, so there are no changes to read."}
    # The same person in another conversation, and another person who sends this conversation's id.
    assert reader.read(person(session="other-chat"), mode, agent_id="engineer") == nothing
    assert reader.read(person(user="bob"), mode, agent_id="engineer") == nothing


@modes
def test_reading_needs_the_permission_to_run_the_agent(reader, saved, mode):
    edit(saved)
    run_context = person(scopes=["agents:writer:run"])
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["error"].startswith("Cannot read the changes:") and "diff" not in result
    assert reader.db.asked == []


@modes
def test_refusals_are_one_sentence(reader, saved, mode):
    run_context = person(scopes=["agents:*:run"])
    assert reader.read(run_context, mode) == {"error": "Give a task_id or an agent_id, one of the two."}
    assert reader.read(run_context, mode, agent_id="engineer", task_id="t-1") == {
        "error": "Give a task_id or an agent_id, one of the two."
    }
    assert reader.read(run_context, mode, agent_id="writer") == {
        "error": "Writer does not work in a sandbox, so it has no checkout of its own to read."
    }
    assert reader.read(run_context, mode, agent_id="nobody")["error"].startswith("Agent not found: nobody")
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context), commit="--output=/tmp/x"))
    # A recorded value that is no commit never reaches git: the clone's own history decides. Every commit in
    # this one was made in place, so all of it is read as the agent's work.
    read = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in read and read["base_commit"] is None
    assert "Every commit in this repository was made in the sandbox" in read["read_from"]


# ----------------------------------------------------------------- a Task


class Tasks:
    """The Task reads the tool makes, standing in for the Company database and registry."""

    def __init__(self, reader, task):
        self.reader, self.value = reader, task

    def __call__(self, agent_os):
        return self

    async def task(self, task_id):
        from fastapi import HTTPException

        if task_id != self.value["id"]:
            raise HTTPException(404, "Task not found")
        return self.value

    def executor(self, value):
        return self.reader.engineer if value["executor_id"] == "engineer" else self.reader.writer

    def run_database(self, value):
        return self.reader.db


@pytest.fixture
def task_reader(monkeypatch, saved):
    from agno.os.routers.company import runs

    reader = Reader(monkeypatch, saved, company=object())
    task = {"id": "t-1", "executor_type": "agent", "executor_id": "engineer", "job_id": "run-1", "session_id": "task-s"}
    monkeypatch.setattr(runs, "_TaskStarter", Tasks(reader, task))
    reader.task = task
    return reader


def test_a_tasks_changes_are_read_from_its_own_session(task_reader, saved):
    edit(saved)
    # Whoever started the Task's run, a person who may read Tasks reads its changes.
    task_reader.rows.append(saved.row(saved.capture(), session="task-s", user="carol"))
    result = task_reader.read(person(scopes=["tasks:read"]), task_id="t-1")
    assert result["task_id"] == "t-1" and result["run_id"] == "run-1" and "+Reviewed." in result["diff"]
    assert task_reader.db.asked == ["task-s"]


def test_a_task_the_person_may_not_read_is_refused_before_anything_is_read(task_reader, saved):
    edit(saved)
    task_reader.rows.append(saved.row(saved.capture(), session="task-s"))
    result = task_reader.read(person(scopes=["agents:engineer:run"]), task_id="t-1")
    assert result["error"].startswith("Cannot read the changes:") and "diff" not in result
    assert task_reader.db.asked == []


def test_task_refusals(task_reader, saved):
    run_context = person()
    assert task_reader.read(run_context, task_id="missing") == {"error": "Cannot read the Task: Task not found"}
    task_reader.task.update(job_id=None)
    assert task_reader.read(run_context, task_id="t-1") == {
        "error": "This Task has not run yet, so its sandbox has saved no checkout."
    }
    task_reader.task.update(job_id="run-1", executor_id="writer")
    assert task_reader.read(run_context, task_id="t-1") == {
        "error": "Writer does not work in a sandbox, so it has no checkout of its own to read."
    }
    task_reader.task.update(executor_type="team", executor_id="crew")
    assert task_reader.read(run_context, task_id="t-1") == {
        "error": "This Task's executor is not an agent that works in a sandbox: no checkout to read."
    }
    task_reader.task.update(executor_type="agent", executor_id="engineer")
    assert task_reader.read(run_context, task_id="t-1") == {
        "error": "Engineer has not run for this Task, so there are no changes to read."
    }
    assert task_reader.read(run_context, "sync", task_id="t-1") == {
        "error": "Reading a Task's sandbox needs an asynchronous run."
    }
    task_reader.os._company_db = None
    assert task_reader.read(run_context, task_id="t-1") == {
        "error": "Company is not running here, so there is no Task to read."
    }


# ----------------------------------------------------------------- what the agent wrote is never run


@modes
def test_nothing_the_agent_configured_in_its_checkout_runs_on_the_host(reader, saved, mode, tmp_path):
    """A filter, a file-system monitor, a hook and an alternate object store set inside the sandbox are
    all in the saved checkout. Reading it runs none of them and follows none of them."""
    edit(saved)
    marker = tmp_path / "ran"
    (saved.checkout / ".gitattributes").write_text("* filter=mark diff=mark\n")
    with (saved.checkout / ".git" / "config").open("a") as config:
        config.write(
            f'[core]\n\tfsmonitor = "touch {marker}"\n\thooksPath = {saved.checkout}/hooks\n'
            f'[filter "mark"]\n\tclean = "touch {marker}; cat"\n\tsmudge = "touch {marker}; cat"\n'
            f'[diff "mark"]\n\ttextconv = "touch {marker}; cat"\n\tcommand = "touch {marker}"\n'
        )
    (saved.checkout / ".git" / "objects" / "info" / "alternates").write_text(str(tmp_path / "elsewhere") + "\n")
    run_context = person()
    reader.rows.append(saved.row(saved.capture(), session=reader.session(run_context)))
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "+Reviewed." in result["diff"]
    assert not marker.exists()


# ----------------------------------------------------------------- when Super Agent has the tool


def manager_of(tmp_path, agents, registry):
    tmp_path.mkdir()
    db = SqliteDb(db_file=str(tmp_path / "os.db"))
    agent_os = AgentOS(
        id="sandbox-changes",
        db=db,
        agents=agents,
        registry=registry,
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        telemetry=False,
    )
    tools = next(tool for tool in agent_os.manager.tools if isinstance(tool, BackgroundRunTools))
    # What Super Agent reads is said as one list, so the sandbox line is a part of a section.
    return db, tools, "\n".join(agent_os.manager.instructions.base)


def test_the_tool_exists_only_on_an_agentos_with_a_sandbox(tmp_path, saved):
    writer = Agent(id="writer", name="Writer", model=ScriptedModel())
    db, tools, instructions = manager_of(tmp_path / "plain", [writer], Registry(agents=[writer]))
    assert "read_sandbox_changes" not in tools.functions and "read_sandbox_changes" not in tools.async_functions
    assert SANDBOX_CHANGES_INSTRUCTIONS not in instructions
    db.close()
    engineer = ClaudeAgent(
        id="engineer", db=PostgresDb(db_url=URL), sandbox=GoneSandbox(saved.store), repository=REPOSITORY
    )
    db, tools, instructions = manager_of(tmp_path / "sandboxed", [writer, engineer], Registry(agents=[writer]))
    assert "read_sandbox_changes" in tools.functions and "read_sandbox_changes" in tools.async_functions
    assert SANDBOX_CHANGES_INSTRUCTIONS in instructions
    # The model is told the same about the tool in a synchronous run.
    described = tools.functions["read_sandbox_changes"].entrypoint.__doc__
    assert described == tools.async_functions["read_sandbox_changes"].entrypoint.__doc__
    assert "read_file does not read" in described
    db.close()
    # A sandbox the registry holds for stored agents counts too.
    db, tools, _ = manager_of(
        tmp_path / "registry", [writer], Registry(agents=[writer], sandboxes=[GoneSandbox(saved.store)])
    )
    assert "read_sandbox_changes" in tools.async_functions
    db.close()


def test_a_finished_work_report_may_read_the_changes():
    assert "read_sandbox_changes" in READ_TOOLS
    said = " ".join(SANDBOX_CHANGES_INSTRUCTIONS.split())
    assert "outside the directory read_file can see" in said
    assert "To check or quote a change the agent made, use read_sandbox_changes." in said


# ----------------------------------------------------------------- several repositories, cloned by the agent


def cloned(saved, name, origin=None):
    """A repository in the sandbox's workspace as git clone leaves it, with one commit on main."""
    upstream = saved.root / "upstream" / name
    upstream.mkdir(parents=True)
    (upstream / "README.md").write_text(f"# {name}\n")
    git(upstream, "init", "--quiet", "--initial-branch=main")
    git(upstream, "add", "--all")
    git(upstream, "commit", "--quiet", "-m", "base")
    target = saved.root / "live" / "workspace" / name
    git(saved.root, "clone", "--quiet", str(upstream), str(target))
    if origin:
        git(target, "remote", "set-url", "origin", origin)
    return target, upstream


def unpinned(saved, reader, run_context, **row):
    """A completed run that recorded no pin, as a sandbox that started with no repository does."""
    shutil.rmtree(saved.checkout, ignore_errors=True)
    saved_row = saved.row(saved.capture(), session=reader.session(run_context), **row)
    del saved_row["run_data"]["metadata"]["sandbox"]["repository"]
    reader.rows.append(saved_row)


@modes
def test_a_repository_the_agent_cloned_itself_is_read_from_where_its_branch_started(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website", origin="https://x-access-token:secret@github.com/acme/website.git")
    base = git(target, "rev-parse", "HEAD")
    git(target, "checkout", "--quiet", "-b", "fix/title")
    (target / "README.md").write_text("# website\n\nA better title.\n")
    git(target, "commit", "--quiet", "-am", "title")
    (target / "notes.txt").write_text("uncommitted\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert (result["path"], result["branch"], result["base_commit"]) == ("website", "fix/title", base)
    # The remote is reported without the credentials the agent cloned it with.
    assert result["repository"] == "https://github.com/acme/website.git" and "secret" not in json.dumps(result)
    assert {entry["path"] for entry in result["changed_files"]} == {"README.md", "notes.txt"}
    assert "+A better title." in result["diff"] and "+uncommitted" in result["diff"]
    assert "repositories" not in result


@modes
def test_work_on_a_pull_request_is_compared_with_the_pull_request_not_with_the_clone(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    git(upstream, "checkout", "--quiet", "-b", "feature")
    (upstream / "feature.txt").write_text("the pull request's own change\n")
    git(upstream, "add", "--all")
    git(upstream, "commit", "--quiet", "-m", "feature")
    head = git(upstream, "rev-parse", "HEAD")
    git(target, "fetch", "--quiet", "origin", "feature")
    git(target, "checkout", "--quiet", "-b", "feature", "FETCH_HEAD")
    (target / "feature.txt").write_text("the pull request's own change\nand the agent's fix\n")
    git(target, "commit", "--quiet", "-am", "fix")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert (result["branch"], result["base_commit"]) == ("feature", head)
    assert "+and the agent's fix" in result["diff"]
    assert "+the pull request's own change" not in result["diff"]


@modes
def test_with_several_repositories_the_one_that_changed_is_read_and_all_are_listed(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    cloned(saved, "api")
    target, _ = cloned(saved, "website")
    (target / "README.md").write_text("# website\n\nChanged.\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["path"] == "website" and "+Changed." in result["diff"]
    assert [(entry["path"], entry["changed"]) for entry in result["repositories"]] == [("api", 0), ("website", 1)]
    assert result["note"].startswith("Only website changed")


@modes
def test_with_several_changed_repositories_they_are_listed_and_one_is_read_by_name(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    for name in ("api", "website"):
        target, _ = cloned(saved, name, origin=f"https://github.com/acme/{name}")
        (target / "README.md").write_text(f"# {name}\n\nChanged {name}.\n")
    unpinned(saved, reader, run_context)
    listed = reader.read(run_context, mode, agent_id="engineer")
    assert "diff" not in listed and [entry["path"] for entry in listed["repositories"]] == ["api", "website"]
    assert listed["note"] == (
        "Several repositories changed: api (1 files), website (1 files). Call again with repository set to one "
        "of them to read its changed files and diff."
    )
    for given in ("api", "acme/api", "https://github.com/acme/api", "ACME/API"):
        result = reader.read(run_context, mode, agent_id="engineer", repository=given)
        assert result["path"] == "api" and "+Changed api." in result["diff"], given
    assert reader.read(run_context, mode, agent_id="engineer", repository="billing") == {
        "error": "The saved sandbox holds no repository named billing. It holds: api, website."
    }


@modes
def test_a_worktree_is_read_as_a_repository_of_its_own(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    side = target.parent / "website-side"
    git(target, "worktree", "add", "--quiet", "-b", "side", str(side))
    (side / "README.md").write_text("# website\n\nSide work.\n")
    # Inside a sandbox the workspace is /workspace, and that is the path a worktree's .git file names.
    (side / ".git").write_text("gitdir: /workspace/website/.git/worktrees/website-side\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert (result["path"], result["branch"]) == ("website-side", "side")
    assert "+Side work." in result["diff"]
    assert [(entry["path"], entry["changed"]) for entry in result["repositories"]] == [
        ("website", 0),
        ("website-side", 1),
    ]


@modes
def test_a_sandbox_with_no_repository_says_so(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    unpinned(saved, reader, run_context)
    assert reader.read(run_context, mode, agent_id="engineer") == {
        "error": "The saved sandbox holds no git repository: the agent cloned none, or removed it."
    }


@modes
def test_a_branch_made_after_the_agent_committed_still_shows_what_it_changed(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    base = git(target, "rev-parse", "HEAD")
    # Commit on the cloned branch first, name the branch after, then commit again.
    (target / "README.md").write_text("# website\n\nFirst change.\n")
    git(target, "commit", "--quiet", "-am", "first")
    git(target, "checkout", "--quiet", "-b", "fix/late-branch")
    (target / "notes.txt").write_text("second change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "second")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert (result["branch"], result["base_commit"]) == ("fix/late-branch", base)
    assert {entry["path"] for entry in result["changed_files"]} == {"README.md", "notes.txt"}
    assert "+First change." in result["diff"] and "+second change" in result["diff"]


@modes
def test_an_amended_commit_and_a_return_to_the_branch_keep_the_same_start(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    base = git(target, "rev-parse", "HEAD")
    git(target, "checkout", "--quiet", "-b", "fix")
    (target / "README.md").write_text("# website\n\nChanged.\n")
    git(target, "commit", "--quiet", "-am", "change")
    git(target, "commit", "--quiet", "--amend", "-m", "change, reworded")
    git(target, "checkout", "--quiet", "main")
    git(target, "checkout", "--quiet", "fix")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["base_commit"] == base and "+Changed." in result["diff"]


@modes
def test_naming_one_repository_does_not_say_the_others_are_unchanged(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    for name in ("api", "docs", "website"):
        target, _ = cloned(saved, name)
        if name != "docs":
            (target / "README.md").write_text(f"# {name}\n\nChanged {name}.\n")
    unpinned(saved, reader, run_context)
    api = reader.read(run_context, mode, agent_id="engineer", repository="api")
    assert "+Changed api." in api["diff"]
    assert api["note"] == (
        "This is api. Other repositories in the sandbox changed too: website (1 files). Call again with "
        "repository set to one of them to read it."
    )
    # A repository that did not change is not said to stand for the whole sandbox either.
    docs = reader.read(run_context, mode, agent_id="engineer", repository="docs")
    assert docs["changed_files"] == [] and "api (1 files), website (1 files)" in docs["note"]
    assert "No repository in the sandbox changed" not in docs["note"]


@modes
def test_a_clone_made_in_the_workspace_itself_is_read(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    upstream = saved.root / "upstream" / "website"
    upstream.mkdir(parents=True)
    (upstream / "README.md").write_text("# website\n")
    git(upstream, "init", "--quiet", "--initial-branch=main")
    git(upstream, "add", "--all")
    git(upstream, "commit", "--quiet", "-m", "base")
    workspace = saved.root / "live" / "workspace"
    # git clone <url> . in the empty folder the agent started in.
    git(workspace, "clone", "--quiet", str(upstream), ".")
    (workspace / "README.md").write_text("# website\n\nChanged at the root.\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert result["path"] == "." and "+Changed at the root." in result["diff"]


@modes
def test_a_remote_that_is_no_url_does_not_stop_the_read(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website", origin="ssh://git@github.com:acme/website.git")
    (target / "README.md").write_text("# website\n\nChanged.\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result and "+Changed." in result["diff"]
    assert result["repository"] == "github.com:acme/website.git"


# ----------------------------------------------------------------- history moved onto newer upstream


def upstream_moves(upstream):
    """Someone else adds a commit upstream, on main."""
    (upstream / "upstream.txt").write_text("someone else's change\n")
    git(upstream, "add", "--all")
    git(upstream, "commit", "--quiet", "-m", "upstream moves")
    return git(upstream, "rev-parse", "HEAD")


@modes
@pytest.mark.parametrize("update", ["fetch and rebase", "pull --rebase", "merge"])
def test_after_a_rebase_or_a_merge_only_the_agents_own_change_is_shown(reader, saved, mode, update):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    git(target, "checkout", "--quiet", "-b", "fix")
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "mine")
    newer = upstream_moves(upstream)
    if update == "fetch and rebase":
        git(target, "fetch", "--quiet", "origin")
        git(target, "rebase", "--quiet", "origin/main")
    elif update == "pull --rebase":
        git(target, "pull", "--quiet", "--rebase", "origin", "main")
    else:
        git(target, "fetch", "--quiet", "origin")
        git(target, "merge", "--quiet", "--no-edit", "origin/main")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    # The work now sits on the newer upstream commit, and that is what it is compared with.
    assert result["base_commit"] == newer
    assert [entry["path"] for entry in result["changed_files"]] == ["mine.txt"]
    assert "upstream.txt" not in result["diff"] and "+the agent's change" in result["diff"]


@modes
def test_a_repository_the_agent_made_itself_is_all_its_work(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    made = saved.root / "live" / "workspace" / "new-project"
    made.mkdir(parents=True)
    (made / "README.md").write_text("# New project\n")
    git(made, "init", "--quiet", "--initial-branch=main")
    git(made, "add", "--all")
    git(made, "commit", "--quiet", "-m", "first")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert result["base_commit"] is None and [entry["path"] for entry in result["changed_files"]] == ["README.md"]
    assert "+# New project" in result["diff"] and "note" not in result
    assert "Every commit in this repository was made in the sandbox" in result["read_from"]


@modes
def test_a_repository_made_with_no_commit_yet_is_read_too(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    made = saved.root / "live" / "workspace" / "new-project"
    made.mkdir(parents=True)
    (made / "README.md").write_text("# New project\n")
    git(made, "init", "--quiet", "--initial-branch=main")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert "+# New project" in result["diff"]


@modes
def test_a_commit_made_in_another_worktree_and_merged_is_the_agents(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    base = git(target, "rev-parse", "HEAD")
    side = target.parent / "website-side"
    git(target, "worktree", "add", "--quiet", "-b", "side", str(side))
    (side / "side.txt").write_text("made beside\n")
    git(side, "add", "--all")
    git(side, "commit", "--quiet", "-m", "side")
    git(target, "merge", "--quiet", "side")
    (side / ".git").write_text("gitdir: /workspace/website/.git/worktrees/website-side\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer", repository="website")
    assert result["base_commit"] == base and "+made beside" in result["diff"]


@modes
def test_a_first_run_whose_files_were_not_saved_is_said_as_that(reader, saved, mode):
    run_context = person()
    row = saved.row(None, session=reader.session(run_context))
    row["run_data"]["metadata"]["sandbox"].update(
        workspace_rolled_back=True,
        unsaved=(
            "This turn's files were not saved: the sandbox's files are over the limit of 1 GiB that can be "
            "saved. The next message in this conversation starts from a new sandbox: this was the "
            "conversation's first turn. Anything already pushed or sent elsewhere is unaffected."
        ),
    )
    reader.rows.append(row)
    assert reader.read(run_context, mode, agent_id="engineer") == {
        "error": "Engineer's latest run in this conversation completed, but its changes cannot be read. This "
        "turn's files were not saved: the sandbox's files are over the limit of 1 GiB that can be saved."
    }


@modes
def test_a_clone_one_commit_deep_is_read_like_any_other(reader, saved, mode):
    """A ready repository holds one commit: its history stops there, and the reader must not look past it."""
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    upstream = saved.root / "upstream" / "website"
    upstream.mkdir(parents=True)
    git(upstream, "init", "--quiet", "--initial-branch=main")
    for number in (1, 2, 3):
        (upstream / "README.md").write_text(f"# website {number}\n")
        git(upstream, "add", "--all")
        git(upstream, "commit", "--quiet", "-m", f"upstream {number}")
    target = saved.root / "live" / "workspace" / "website"
    git(saved.root, "clone", "--quiet", "--depth=1", "file://" + str(upstream), str(target))
    assert git(target, "rev-parse", "--is-shallow-repository") == "true"
    base = git(target, "rev-parse", "HEAD")
    git(target, "checkout", "--quiet", "-b", "fix")
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "mine")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert result["base_commit"] == base and [entry["path"] for entry in result["changed_files"]] == ["mine.txt"]


# ----------------------------------------------------------------- commits the agent rewrote or made elsewhere


@modes
@pytest.mark.parametrize("depth", ["full", "one commit"])
def test_an_amended_commit_is_compared_with_the_commit_as_it_was(reader, saved, mode, depth):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    upstream = saved.root / "upstream" / "website"
    upstream.mkdir(parents=True)
    git(upstream, "init", "--quiet", "--initial-branch=main")
    for number in (1, 2):
        (upstream / f"upstream-{number}.txt").write_text(f"upstream {number}\n")
        git(upstream, "add", "--all")
        git(upstream, "commit", "--quiet", "-m", f"upstream {number}")
    target = saved.root / "live" / "workspace" / "website"
    shallow = ["--depth=1"] if depth == "one commit" else []
    git(saved.root, "clone", "--quiet", *shallow, "file://" + str(upstream), str(target))
    tip = git(target, "rev-parse", "HEAD")
    # Only the message of the last upstream commit is changed, then changed again: no file differs.
    git(target, "commit", "--quiet", "--amend", "-m", "upstream 2, reworded")
    git(target, "commit", "--quiet", "--amend", "-m", "upstream 2, reworded again")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert result["base_commit"] == tip and result["changed_files"] == [] and result["diff"] == ""
    # A file added in the amend, and a commit after it, are the agent's and nothing else is.
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "--amend", "-m", "upstream 2, with a file")
    (target / "more.txt").write_text("and more\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "more")
    reader.rows.clear()
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["base_commit"] == tip
    assert [entry["path"] for entry in result["changed_files"]] == ["mine.txt", "more.txt"]


def pull_request_branch(saved):
    """A clone on someone else's pull request branch, with upstream's main one commit ahead of it."""
    target, upstream = cloned(saved, "website")
    git(upstream, "checkout", "--quiet", "-b", "feature")
    (upstream / "feature.txt").write_text("the pull request's own change\n")
    git(upstream, "add", "--all")
    git(upstream, "commit", "--quiet", "-m", "feature")
    git(upstream, "checkout", "--quiet", "main")
    newer = upstream_moves(upstream)
    git(target, "fetch", "--quiet", "origin")
    git(target, "checkout", "--quiet", "-b", "feature", "origin/feature")
    return target, newer


@modes
def test_a_rebase_of_commits_the_agent_did_not_make_is_said(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, newer = pull_request_branch(saved)
    git(target, "rebase", "--quiet", "origin/main")
    (target / "fix.txt").write_text("the agent's fix\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "fix")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["base_commit"] == newer
    # The pull request's own file is in the diff, and the note says whose it is not.
    assert {entry["path"] for entry in result["changed_files"]} == {"feature.txt", "fix.txt"}
    assert result["note"] == (
        "The agent rebased this branch, and some of the commits on it were not its own. Their changes may be in "
        "this diff too: it is everything on the branch since base_commit, which can be more than the agent wrote."
    )


@modes
def test_a_merge_that_brings_in_others_commits_is_said(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = pull_request_branch(saved)
    (target / "fix.txt").write_text("the agent's fix\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "fix")
    git(target, "merge", "--quiet", "--no-edit", "origin/main")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    # One commit cannot be the base of both sides of the merge, so the note says the diff can hold others' work.
    assert "fix.txt" in {entry["path"] for entry in result["changed_files"]}
    assert result["note"] == MERGED_NOTE


MERGED_NOTE = (
    "Commits that were not the agent's own came onto this branch with its work, by a merge or a pull. Their "
    "changes may be in this diff too: it is everything on the branch since base_commit, which can be more than "
    "the agent wrote."
)


@modes
def test_a_fast_forward_pull_on_top_of_the_agents_commits_keeps_them_in_the_diff(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    start = git(target, "rev-parse", "HEAD")
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "mine")
    # The agent pushes; a reviewer adds a commit on top; the agent pulls it, a fast-forward.
    git(target, "push", "--quiet", "origin", "HEAD:refs/heads/review")
    git(upstream, "checkout", "--quiet", "review")
    (upstream / "review.txt").write_text("the reviewer's change\n")
    git(upstream, "add", "--all")
    git(upstream, "commit", "--quiet", "-m", "review")
    git(upstream, "checkout", "--quiet", "main")
    git(target, "pull", "--quiet", "--ff-only", "origin", "review")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    # Compared with where the agent's work started, so its own commit is not hidden by the one pulled on top.
    assert result["base_commit"] == start
    assert {entry["path"] for entry in result["changed_files"]} == {"mine.txt", "review.txt"}
    assert result["note"] == MERGED_NOTE


@modes
def test_a_plain_amend_of_someone_elses_commit_gets_no_merge_note(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    tip = git(target, "rev-parse", "HEAD")
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "--amend", "-m", "base, with the agent's file")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    # Nothing was pulled or merged: only the agent's edit, and no note about others' commits.
    assert result["base_commit"] == tip
    assert [entry["path"] for entry in result["changed_files"]] == ["mine.txt"]
    assert "note" not in result, result


@modes
def test_a_fast_forward_pull_on_top_of_an_amend_keeps_the_amend_in_the_diff(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    # The clone starts at someone else's commit, and the agent amends it with a file of its own.
    tip = git(target, "rev-parse", "HEAD")
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "--amend", "-m", "base, with the agent's file")
    git(target, "push", "--quiet", "origin", "HEAD:refs/heads/review")
    git(upstream, "checkout", "--quiet", "review")
    (upstream / "review.txt").write_text("the reviewer's change\n")
    git(upstream, "add", "--all")
    git(upstream, "commit", "--quiet", "-m", "review")
    git(upstream, "checkout", "--quiet", "main")
    git(target, "pull", "--quiet", "--ff-only", "origin", "review")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    # The amend is the agent's work: the base is the commit as it was before it, not the reviewer's tip.
    assert result["base_commit"] == tip
    assert {entry["path"] for entry in result["changed_files"]} == {"mine.txt", "review.txt"}
    assert result["note"] == MERGED_NOTE


@modes
def test_a_fast_forward_cherry_pick_is_not_counted_as_the_agents_commit(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    newer = upstream_moves(upstream)
    git(target, "fetch", "--quiet", "origin")
    # The branch only moves to upstream's commit: git logs it as cherry-pick: fast-forward and makes no commit.
    git(target, "cherry-pick", "--ff", newer)
    (target / "mine.txt").write_text("the agent's change\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert result["base_commit"] == newer
    assert [entry["path"] for entry in result["changed_files"]] == ["mine.txt"]


@modes
def test_an_orphan_branch_is_compared_with_the_commit_the_clone_started_at(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    start = git(target, "rev-parse", "HEAD")
    # A branch with no commit yet: its files are still upstream's, from the clone.
    git(target, "checkout", "--quiet", "--orphan", "fresh")
    (target / "mine.txt").write_text("the agent's change\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    assert result["base_commit"] == start
    assert [entry["path"] for entry in result["changed_files"]] == ["mine.txt"]


@modes
def test_a_new_session_does_not_pin_a_folder_named_repository(reader, saved, mode):
    run_context = person()
    # A new session records its first ready repository's commit, and writes no native/repository.json.
    (saved.root / "live" / "native" / "repository.json").unlink()
    shutil.rmtree(saved.checkout)
    # The agent cloned another repository into a folder that happens to be named repository.
    target, _ = cloned(saved, "repository")
    base = git(target, "rev-parse", "HEAD")
    (target / "notes.txt").write_text("the agent's note\n")
    row = saved.row(saved.capture(), session=reader.session(run_context), commit="f" * 40)
    reader.rows.append(row)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert "error" not in result, result
    # Compared with its own history, not with the recorded commit, which it does not hold.
    assert result["base_commit"] == base
    assert [entry["path"] for entry in result["changed_files"]] == ["notes.txt"]


@modes
def test_a_rebase_of_the_agents_own_commits_gets_no_such_note(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    git(target, "checkout", "--quiet", "-b", "fix")
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "mine")
    upstream_moves(upstream)
    git(target, "fetch", "--quiet", "origin")
    git(target, "rebase", "--quiet", "origin/main")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert [entry["path"] for entry in result["changed_files"]] == ["mine.txt"] and "note" not in result


@modes
def test_a_commit_made_in_a_worktree_that_is_since_removed_is_still_the_agents(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    base = git(target, "rev-parse", "HEAD")
    side = target.parent / "website-side"
    git(target, "worktree", "add", "--quiet", "-b", "topic", str(side))
    (side / "side.txt").write_text("made beside\n")
    git(side, "add", "--all")
    git(side, "commit", "--quiet", "-m", "side")
    # The work is taken into main, and the worktree is removed: its own log goes with it.
    git(target, "merge", "--quiet", "--ff-only", "topic")
    git(target, "worktree", "remove", str(side))
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["base_commit"] == base and "+made beside" in result["diff"]


@modes
def test_a_branch_named_like_one_of_gits_steps_is_not_taken_for_a_commit(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    newer = upstream_moves(upstream)
    git(target, "fetch", "--quiet", "origin")
    git(target, "checkout", "--quiet", "-b", "review/(edit)", "origin/main")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["base_commit"] == newer and result["changed_files"] == []


@pytest.mark.parametrize(
    "message, made",
    [
        ("commit: a change", True),
        ("commit (amend): a change", True),
        ("commit (initial): first", True),
        ("commit (merge): Merge branch 'side'", True),
        ("cherry-pick: a change", True),
        ("revert: Revert a change", True),
        ("am: a change", True),
        ("rebase (pick): a change", True),
        ("rebase -i (squash): a change", True),
        ("rebase (merge): Merge branch 'side'", True),
        ("pull --rebase origin main (pick): a change", True),
        ("merge origin/main: Merge made by the 'ort' strategy.", True),
        ("pull: Merge made by the 'ort' strategy.", True),
        ("clone: from https://github.com/acme/website", False),
        ("checkout: moving from main to review/(edit)", False),
        ("checkout: moving from main to commit", False),
        ("branch: Created from origin/main", False),
        ("merge origin/main: Fast-forward", False),
        ("pull: Fast-forward", False),
        ("rebase (start): checkout origin/main", False),
        ("rebase (finish): returning to refs/heads/fix", False),
        ("reset: moving to HEAD~1", False),
        ("fetch origin: storing head", False),
        # A pull that names where it pulls from has a colon in the action itself.
        ("pull https://github.com/acme/website main: Merge made by the 'ort' strategy.", True),
        ("pull --rebase https://github.com/acme/website main (pick): a change", True),
        ("pull --rebase git@github.com:acme/website main (pick): fix: a change", True),
        ("pull https://github.com/acme/website main: Fast-forward", False),
        ("pull git@github.com:acme/website main: Fast-forward", False),
        ("pull --rebase https://github.com/acme/website main (start): checkout abc", False),
    ],
)
def test_which_of_gits_log_records_are_commits_made_here(message, made):
    assert background_runs._makes_a_commit(*background_runs._action(message)) is made


@modes
@pytest.mark.parametrize("how", ["--no-rebase", "--rebase"])
def test_a_pull_that_names_a_url_still_shows_the_agents_change(reader, saved, mode, how):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, upstream = cloned(saved, "website")
    (target / "mine.txt").write_text("the agent's change\n")
    git(target, "add", "--all")
    git(target, "commit", "--quiet", "-m", "mine")
    newer = upstream_moves(upstream)
    # The URL is in git's log record of the pull, colon and all.
    git(target, "pull", "--quiet", "--no-edit", how, "file://" + str(upstream), "main")
    assert "file://" in (target / ".git" / "logs" / "HEAD").read_text()
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert result["base_commit"] == newer
    assert [entry["path"] for entry in result["changed_files"]] == ["mine.txt"]


@modes
def test_a_history_git_cannot_read_is_said_as_not_compared(reader, saved, mode):
    reader.engineer.repository = None
    run_context = person()
    shutil.rmtree(saved.checkout)
    target, _ = cloned(saved, "website")
    # The branch names a commit the saved files do not hold.
    (target / ".git" / "refs" / "heads" / "main").write_text("1" * 40 + "\n")
    unpinned(saved, reader, run_context)
    result = reader.read(run_context, mode, agent_id="engineer")
    assert set(result) == {"error"} and result["error"].startswith("website: git could not compare the saved files")
