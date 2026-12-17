"""Repository configuration and real local Git clones without model calls."""

import asyncio
import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from agno.sandbox import Repository, repository

SPEC = {"url": "https://github.com/example/application", "branch": "main"}


@pytest.fixture
def local_repository(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    real_run = subprocess.run

    def git(*args, cwd=source):
        return real_run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "--initial-branch=main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (source / "app.py").write_text("version = 1\n")
    git("add", ".")
    git("commit", "-m", "initial")
    sha = git("rev-parse", "HEAD")
    calls = []

    def local_run(args, **kwargs):
        calls.append((list(args), dict(kwargs)))
        # GitHub is this local repository. A file URL keeps the clone one commit deep, as a remote does.
        args = ["file://" + str(source) if value == SPEC["url"] else value for value in args]
        return real_run(args, **kwargs)

    for name in repository.TOKEN_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(repository.subprocess, "run", local_run)
    return source, sha, calls, git


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/repo",
        "https://token@github.com/a/b",
        "https://evil.test/a/b",
        "https://github.com/../b",
        "https://github.com/a/b?token=secret",
        "https://github.com/a/b#main",
        "https://github.com:443/a/b",
    ],
)
def test_invalid_url(url):
    with pytest.raises(ValueError, match="repository.url"):
        Repository(url)


@pytest.mark.parametrize(
    "branch",
    [
        "",
        "-main",
        "HEAD",
        "a..b",
        "a.lock",
        "a.lock/b",
        ".a",
        "a/.b",
        "a/",
        "/a",
        "a//b",
        "a.",
        "a@{b",
        "a b",
        "a~b",
        "a^b",
        "a:b",
        "a?b",
        "a*b",
        "a[b",
        "a\\b",
        "a\n",
        "a\x7fb",
        "main",
        "feature/nested",
        "@",
        "a@b",
        "release-v1",
        "refs/heads/main",
        "café",
    ],
)
def test_branch_rules_match_git(branch):
    valid = subprocess.run(["git", "check-ref-format", "--branch", branch], capture_output=True).returncode == 0
    if valid:
        assert Repository(SPEC["url"], branch).branch == branch
    else:
        with pytest.raises(ValueError, match="repository.branch"):
            Repository(SPEC["url"], branch)


def test_config_validation_has_no_subprocess(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("configuration invoked Git"))
    assert Repository(SPEC["url"]).branch is None and Repository(**SPEC).branch == "main"
    for value in ({**SPEC, "token": "secret"}, {"url": SPEC["url"], "commit": "a" * 40}):
        with pytest.raises(ValueError):
            repository.validate_repository(value)


def test_runtime_fingerprint_includes_repository(tmp_path, monkeypatch):
    from agno.sandbox import SandboxError, runtime

    monkeypatch.setenv("AGNO_SANDBOX_TEST_RUNTIME", "1")
    monkeypatch.setattr(runtime.subprocess, "Popen", lambda *a, **kw: None)
    monkeypatch.setattr(runtime, "_process_start", lambda pid: "test-start")
    request = {
        "version": 1,
        "execution_id": "first",
        "sdk": "fixture",
        "input": "inspect",
        "agent_id": "a",
        "session_id": "s",
        "run_id": "r",
        "config": {"repository": SPEC},
    }
    runtime._start(tmp_path, request)
    request["config"]["repository"] = {**SPEC, "branch": "other"}
    with pytest.raises(SandboxError, match="different input"):
        runtime._start(tmp_path, request)


@pytest.mark.parametrize(
    "override",
    [
        {"url": SPEC["url"], "commit": "a" * 40},
        {"url": "https://github.com/other/repo", "branch": "main"},
        {"commit": "short"},
        {"commit": 123},
        {"branch": "../invalid"},
        {"branch": "-invalid"},
        {"branch": "main", "commit": "a" * 40},
        {},
        None,
    ],
)
def test_invalid_metadata_refused_without_network(tmp_path, monkeypatch, override):
    from agno.agents.codex import CodexAgent
    from agno.sandbox._harness import submission
    from agno.sandbox.docker import DockerSandbox

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("network/Git called"))
    agent = CodexAgent(sandbox=DockerSandbox(image="fixture"), repository=Repository(**SPEC))
    with pytest.raises(ValueError):
        submission(agent, "inspect", {"metadata": {"repository": override}})


@pytest.mark.parametrize("method", ["run", "arun", "stream"])
def test_coordinator_wrappers_preserve_metadata(method):
    from types import SimpleNamespace

    from agno.run.agent import RunOutput
    from agno.sandbox.coordinator import SandboxCoordinator

    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store = SimpleNamespace(db=None, _sync=lambda fn, *a, **kw: asyncio.run(fn(*a, **kw)))
    captured = []

    async def stream(session_id, **kwargs):
        captured.append(kwargs)
        yield RunOutput(run_id="r")

    coordinator.astream = stream
    metadata = {"repository": {"commit": "a" * 40}}
    value = getattr(coordinator, method)(
        "session", agent_id="a", run_id="r", input="inspect", sdk="fixture", metadata=metadata
    )
    if method == "arun":
        asyncio.run(value)
    elif method == "stream":
        list(value)
    assert captured[0]["metadata"] == metadata


@pytest.mark.parametrize("sync", [False, True])
def test_runtime_client_preserves_metadata(sync):
    from agno.sandbox import SandboxHandle
    from agno.sandbox.client import SandboxRuntimeClient

    client = SandboxRuntimeClient(None)
    captured = []

    async def rpc(handle, operation, request):
        captured.append(request)
        return {"accepted": True}

    client._rpc = rpc
    handle = SandboxHandle("ref", "name", "a", "s", 1, "running", "digest")
    metadata = {"repository": {"branch": "release"}}
    kwargs = dict(execution_id="e", run_id="r", sdk="fixture", input="inspect", metadata=metadata)
    if sync:
        client.start(handle, **kwargs)
    else:
        asyncio.run(client.astart(handle, **kwargs))
    assert captured[0]["metadata"] == metadata


@pytest.mark.asyncio
async def test_non_repository_runtime_keeps_github_token_support(tmp_path, monkeypatch):
    from agno.sandbox import runtime

    directory = tmp_path / "jobs/first"
    directory.mkdir(parents=True)
    monkeypatch.setenv("GITHUB_TOKEN", "publishing-token")
    monkeypatch.setenv("AGNO_SANDBOX_WORKSPACE", str(tmp_path / "workspace"))
    request = dict(sdk="fixture", input="inspect", agent_id="a", session_id="s", run_id="r", config={})
    result = await runtime._execute(directory, request)
    assert result["type"] == "execution_finished"


# ----------------------------------------------------------------- the clone a new sandbox starts with


def test_a_listed_repository_is_an_ordinary_clone_one_commit_deep(tmp_path, local_repository):
    source, sha, calls, git = local_repository
    (source / "app.py").write_text("version = 2\n")
    git("commit", "-am", "second")
    head = git("rev-parse", "HEAD")
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    state = repository._prepare([SPEC], workspace, native)
    target = workspace / "application"
    assert state == {"cwd": str(target), "repositories": [{**SPEC, "path": str(target), "commit": head}]}
    assert json.loads((native / "repositories.json").read_text()) == state
    # On its branch, with a remote that fetches every branch, and no history behind the one commit.
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=target) == "main"
    assert git("rev-parse", "--is-shallow-repository", cwd=target) == "true"
    assert git("rev-list", "--count", "HEAD", cwd=target) == "1"
    assert git("config", "--get", "remote.origin.fetch", cwd=target) == "+refs/heads/*:refs/remotes/origin/*"
    assert (target / ".git/logs/refs/heads/main").read_text().split()[1] == head


def test_later_turns_leave_the_agents_work_alone(tmp_path, local_repository):
    source, sha, calls, git = local_repository
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    state = repository._prepare([SPEC], workspace, native)
    target = workspace / "application"
    git("checkout", "-b", "fix", cwd=target)
    (target / "app.py").write_text("version = 3\n")
    (target / "untracked").write_text("keep me")
    count = len(calls)
    assert repository._prepare([SPEC], workspace, native, resume=True) == state
    assert len(calls) == count
    assert (target / "app.py").read_text() == "version = 3\n" and (target / "untracked").read_text() == "keep me"
    # A repository the agent removed is not cloned again.
    shutil.rmtree(target)
    assert repository._prepare([SPEC], workspace, native, resume=True) == state
    assert not target.exists() and len(calls) == count


def test_no_repository_starts_in_an_empty_workspace(tmp_path):
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    assert repository._prepare([], workspace, native) == {"cwd": str(workspace), "repositories": []}
    note = repository.agent_note({"cwd": str(workspace), "repositories": []})
    assert "No repository is cloned yet." in note
    assert "Clone any other repository the work needs under /workspace" in note
    # Only the folder a harness starts in has its rules given to it, so the agent is told to read the others.
    assert "Before you work in a repository, read its AGENTS.md or CLAUDE.md when it has one." in note
    # A command left in the background is stopped with the turn, and the next turn starts with a notice of it.
    assert note.endswith(
        "Nothing keeps running between turns, so finish or stop background commands before you end a turn, "
        "and wait for a clone to finish."
    )


def test_several_repositories_are_cloned_side_by_side_and_one_that_fails_is_noted(tmp_path, local_repository):
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    missing = {"url": "https://github.com/example/missing", "branch": "main"}
    state = repository._prepare([SPEC, missing], workspace, native)
    assert state["cwd"] == str(workspace)
    first, second = state["repositories"]
    assert first["commit"] and first["path"] == str(workspace / "application")
    assert second["url"] == missing["url"] and "commit" not in second and second["error"]
    assert not (workspace / "missing").exists() and not (workspace / ".repository-prepare").exists()
    note = repository.agent_note(state)
    assert f"{workspace / 'application'} is {SPEC['url']} on branch main" in note
    assert f"{missing['url']} could not be cloned" in note and "clone it yourself when the work needs it" in note
    # The failed one is tried once per session, not on every turn.
    assert repository._prepare([SPEC, missing], workspace, native, resume=True) == state


def test_a_conversation_that_began_with_no_repository_keeps_its_folder(tmp_path, local_repository):
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    repository._prepare([], workspace, native)
    state = repository._prepare([SPEC], workspace, native, resume=True)
    # The repository listed since is cloned; the folder the harness started in does not move.
    assert state["cwd"] == str(workspace) and state["repositories"][0]["commit"]
    (native / "repositories.json").unlink()
    assert repository._prepare([SPEC], workspace, native, resume=True)["cwd"] == str(workspace)


def test_a_session_pinned_before_keeps_its_checkout_whatever_is_listed_now(tmp_path):
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    (workspace / "repository" / ".git").mkdir(parents=True)
    native.mkdir(parents=True)
    pin = {**SPEC, "commit": "a" * 40}
    (native / "repository.json").write_text(json.dumps(pin))
    for listed in ([], [SPEC], [{"url": "https://github.com/example/other", "branch": "main"}]):
        state = repository._prepare(listed, workspace, native, resume=True)
        assert state == {"cwd": str(workspace / "repository"), "repositories": [{**pin, "path": state["cwd"]}]}
    assert not (native / "repositories.json").exists()
    assert (workspace / "repository/.git/info/exclude").read_text() == "/.agno/\n"


@pytest.mark.parametrize("variable", ["GITHUB_READ_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"])
def test_the_token_is_read_from_any_of_its_names_and_stays_in_the_child_environment(
    tmp_path, monkeypatch, local_repository, variable
):
    _, _, calls, git = local_repository
    monkeypatch.setenv(variable, "private-token")
    monkeypatch.setenv("GIT_TRACE", "1")
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    state = repository._prepare([SPEC], workspace, native)
    target = workspace / "application"
    assert state["repositories"][0]["commit"]
    header = "Authorization: Basic " + base64.b64encode(b"x-access-token:private-token").decode()
    for args, kwargs in calls:
        env = kwargs["env"]
        assert "private-token" not in " ".join(args) and header not in " ".join(args)
        assert all(name not in env for name in repository.TOKEN_VARIABLES) and "GIT_TRACE" not in env
        assert env["GIT_CONFIG_GLOBAL"] and env["GIT_CONFIG_NOSYSTEM"] == "1"
    clone_env = calls[0][1]["env"]
    assert header in [clone_env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(clone_env["GIT_CONFIG_COUNT"]))]
    for stored in (target / ".git/config", native / "repositories.json"):
        assert "private-token" not in stored.read_text() and header not in stored.read_text()


def test_a_token_github_rejects_does_not_stop_a_public_clone(tmp_path, monkeypatch, local_repository):
    monkeypatch.setenv("GH_TOKEN", "expired-token")
    real = repository.subprocess.run

    def reject_tokens(args, **kwargs):
        if "clone" in args and int(kwargs["env"]["GIT_CONFIG_COUNT"]) == 4:
            return subprocess.CompletedProcess(args, 128, "", "fatal: Authentication failed for github.com")
        return real(args, **kwargs)

    monkeypatch.setattr(repository.subprocess, "run", reject_tokens)
    state = repository._prepare([SPEC], tmp_path / "workspace", tmp_path / "runtime/native")
    assert state["repositories"][0]["commit"]


def test_uploads_stay_out_of_the_clone_the_agent_starts_in(tmp_path, local_repository):
    _, _, _, git = local_repository
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    repository._prepare([SPEC], workspace, native)
    target = workspace / "application"
    upload = target / ".agno/uploads/run-1/brief.pdf"
    upload.parent.mkdir(parents=True)
    upload.write_bytes(b"%PDF")
    (target / "notes.txt").write_text("tracked")
    git("add", ".", cwd=target)
    assert git("status", "--porcelain", "--untracked-files=all", cwd=target).splitlines() == ["A  notes.txt"]


@pytest.mark.parametrize("kind", ["commit", "branch"])
def test_a_first_turn_override_sets_the_commit_or_branch_of_the_first_repository(tmp_path, local_repository, kind):
    source, sha, _, git = local_repository
    git("checkout", "-b", "release")
    (source / "app.py").write_text("version = 2\n")
    git("commit", "-am", "release")
    release = git("rev-parse", "HEAD")
    git("checkout", "main")
    override = {"commit": sha} if kind == "commit" else {"branch": "release"}
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    state = repository._prepare([SPEC], workspace, native, override=override)
    entry = state["repositories"][0]
    assert entry["commit"] == (sha if kind == "commit" else release)
    assert entry["branch"] == ("main" if kind == "commit" else "release")


def test_the_folder_is_the_repository_name_or_owner_and_name_when_two_share_it():
    listed = [
        {"url": "https://github.com/a/web"},
        {"url": "https://github.com/b/Web"},
        {"url": "https://github.com/a/api"},
    ]
    assert repository.directory_names(listed) == ["a-web", "b-Web", "api"]
    assert repository.directory_names([{"url": "https://github.com/a/.github"}]) == ["a-.github"]
    # owner-name can equal another repository's own name: each still gets a folder of its own.
    clashing = [
        {"url": "https://github.com/acme/api"},
        {"url": "https://github.com/other/api"},
        {"url": "https://github.com/third/acme-api"},
    ]
    assert repository.directory_names(clashing) == ["acme-api", "other-api", "acme-api-2"]


def test_the_workspace_report_names_every_repository_without_credentials(tmp_path, local_repository):
    _, sha, _, git = local_repository
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    repository._prepare([SPEC], workspace, native)
    with_token = "https://x-access-token:secret@github.com/example/application.git"
    git("remote", "set-url", "origin", with_token, cwd=workspace / "application")
    (workspace / "notes").mkdir()
    assert repository._workspace_repositories(workspace) == [
        {
            "path": str(workspace / "application"),
            "commit": sha,
            "branch": "main",
            "url": "https://github.com/example/application.git",
        }
    ]


@pytest.mark.parametrize("sdk", ["claude", "codex"])
def test_agent_configuration(sdk, monkeypatch):
    from agno.agents.claude import ClaudeAgent
    from agno.agents.codex import CodexAgent
    from agno.sandbox._harness import _execution, env, submission
    from agno.sandbox.docker import DockerSandbox

    cls = ClaudeAgent if sdk == "claude" else CodexAgent
    configured = Repository(**SPEC)
    other = Repository("https://github.com/example/website", branch="dev")
    with pytest.raises(TypeError, match="Repository"):
        cls(repository=SPEC)
    with pytest.raises(TypeError, match="Repository"):
        cls(repositories=[SPEC])
    # Without a sandbox the list has nothing to clone into, and is no error.
    assert cls(repository=configured).repository == configured
    # No repository is the default: the sandbox starts empty.
    assert "repository" not in _execution(cls(sandbox=DockerSandbox(image="fixture")), "inspect", {})["config"]
    agent = cls(sandbox=DockerSandbox(image="fixture"), repository=configured)
    assert _execution(agent, "inspect", {})["config"]["repository"] == SPEC
    assert submission(agent, "inspect", {}) == {}
    several = cls(sandbox=DockerSandbox(image="fixture"), repository=configured, repositories=[other, configured])
    config = _execution(several, "inspect", {})["config"]
    assert config["repositories"] == [SPEC, {"url": other.url, "branch": "dev"}] and "repository" not in config
    one_listed = cls(sandbox=DockerSandbox(image="fixture"), repositories=[other])
    assert _execution(one_listed, "inspect", {})["config"]["repository"] == {"url": other.url, "branch": "dev"}
    monkeypatch.setenv("GITHUB_READ_TOKEN", "host-only-secret")
    assert "GITHUB_READ_TOKEN" not in env(agent)
    for method in (agent.run, agent.arun):
        for stream in (False, True):
            with pytest.raises(ValueError, match="agent.repository"):
                method("inspect", repository=None, stream=stream)
    with pytest.raises(ValueError, match="Unsupported sandbox run options: repository"):
        submission(agent, "inspect", {"repository": SPEC})
    # Any of the token names is passed on as it is given.
    for name in ("GITHUB_TOKEN", "GH_TOKEN", "GITHUB_READ_TOKEN"):
        with_token = cls(sandbox=DockerSandbox(image="fixture", env={name: "a-token"}), repository=configured)
        assert env(with_token)[name] == "a-token"


@pytest.mark.parametrize("sdk", ["claude", "codex"])
def test_the_runtime_starts_the_agent_in_its_folder_and_tells_it_what_is_ready(tmp_path, sdk):
    from agno.sandbox import runtime

    request = {
        "agent_id": "agent",
        "sdk": sdk,
        "config": {"repository": SPEC},
        "_sandbox_cwd": "/workspace/application",
        "_sandbox_note": "You work in a sandbox of your own.",
    }
    agent = runtime._agent(request, tmp_path)
    try:
        assert str(agent.cwd) == "/workspace/application"
        assert agent.repository is None and agent.repositories is None
        told = agent.system_prompt if sdk == "claude" else agent.instructions
        assert told == "You work in a sandbox of your own."
    finally:
        agent.db.db_engine.dispose()


def test_the_note_is_added_to_the_instructions_the_agent_already_has(tmp_path):
    from agno.sandbox import runtime

    def build(sdk, config):
        request = {"agent_id": "agent", "sdk": sdk, "config": config, "_sandbox_note": "NOTE"}
        agent = runtime._agent(request, tmp_path)
        agent.db.db_engine.dispose()
        return agent

    preset = {"type": "preset", "preset": "claude_code"}
    assert build("claude", {"system_prompt": preset}).system_prompt == {**preset, "append": "NOTE"}
    assert build("claude", {"system_prompt": {**preset, "append": "Mine."}}).system_prompt["append"] == "Mine.\n\nNOTE"
    assert build("claude", {"system_prompt": "Mine."}).system_prompt == "Mine.\n\nNOTE"
    assert build("codex", {"instructions": "Mine."}).instructions == "Mine.\n\nNOTE"
    assert str(build("codex", {}).cwd) == "/workspace"
    custom = {"type": "custom", "prompt": "Mine."}
    assert build("claude", {"system_prompt": custom}).system_prompt == {**custom, "prompt": "Mine.\n\nNOTE"}


def test_a_prompt_file_gets_the_note_in_a_copy_of_its_own_for_the_turn(tmp_path):
    from agno.sandbox import runtime

    def told(path, cwd=None):
        """The prompt the agent is given, the copy's text, and whether the copy is gone once released."""
        request = {"agent_id": "agent", "sdk": "claude", "config": {"system_prompt": {"type": "file", "path": path}}}
        request.update(_sandbox_note="NOTE", **({"_sandbox_cwd": cwd} if cwd else {}))
        agent = runtime._agent(request, tmp_path)
        prompt = agent.system_prompt
        text = Path(prompt["path"]).read_text() if prompt["path"] != path else None
        runtime._release(agent)
        return prompt, text, not Path(prompt["path"]).exists() or prompt["path"] == path

    prompt_file = tmp_path / "prompt.md"
    prompt_file.write_text("From a file.")
    prompt, text, removed = told(str(prompt_file))
    assert prompt["type"] == "file" and prompt["path"] != str(prompt_file)
    assert text == "From a file.\n\nNOTE" and prompt_file.read_text() == "From a file." and removed
    # A prompt too long for one command-line argument stays a file, never inline text.
    prompt_file.write_text("x" * 300_000)
    prompt, text, removed = told(str(prompt_file))
    assert prompt["type"] == "file" and text.endswith("\n\nNOTE") and removed
    # A file the sandbox cannot read is left as it is.
    missing = str(tmp_path / "missing.md")
    assert told(missing)[0] == {"type": "file", "path": missing}
    # A relative path is read from the directory Claude starts in, not the runtime's own.
    checkout = tmp_path / "checkout"
    (checkout / "prompts").mkdir(parents=True)
    (checkout / "prompts" / "agent.md").write_text("From the checkout.")
    assert told("prompts/agent.md", cwd=str(checkout))[1] == "From the checkout.\n\nNOTE"
    # A configured file at the path the runtime once wrote to is never changed, so notes do not pile up.
    configured = tmp_path / "system-prompt.md"
    configured.write_text("Mine.")
    for _ in range(2):
        prompt, text, removed = told(str(configured))
        assert text == "Mine.\n\nNOTE" and removed
    assert configured.read_text() == "Mine."


@pytest.mark.asyncio
async def test_a_turn_reports_what_was_cloned_and_what_the_workspace_holds(tmp_path, monkeypatch, local_repository):
    from agno.sandbox import runtime

    source, sha, _, _ = local_repository
    directory = tmp_path / "runtime/jobs/first"
    directory.mkdir(parents=True)
    workspace = tmp_path / "workspace"
    monkeypatch.setenv("AGNO_SANDBOX_WORKSPACE", str(workspace))
    seen = {}

    async def harness(directory, request, *rest):
        seen.update(cwd=request["_sandbox_cwd"], note=request["_sandbox_note"])
        return {"type": "execution_finished"}

    monkeypatch.setattr(runtime, "_execute_harness", harness)
    missing = {"url": "https://github.com/example/missing", "branch": "main"}
    request = dict(sdk="fixture", input="inspect", agent_id="a", session_id="s", run_id="r")
    result = await runtime._execute(directory, {**request, "config": {"repositories": [SPEC, missing]}})
    # What the workspace holds is added after the turn, outside its time limit.
    assert "repositories" not in result
    runtime._report_workspace(result)
    assert seen["cwd"] == str(workspace) and "could not be cloned" in seen["note"]
    assert result["repository"] == {**SPEC, "commit": sha}
    assert result["repositories"] == [
        {"path": str(workspace / "application"), "commit": sha, "branch": "main", "url": "file://" + str(source)}
    ]
    assert [item["url"] for item in result["repositories_not_cloned"]] == [missing["url"]]


@pytest.mark.asyncio
async def test_a_session_whose_repository_is_no_longer_listed_still_runs(tmp_path, monkeypatch):
    from agno.sandbox import runtime

    native = tmp_path / "runtime/native"
    native.mkdir(parents=True)
    (native / "repository.json").write_text(json.dumps({**SPEC, "commit": "a" * 40}))
    directory = tmp_path / "runtime/jobs/run"
    directory.mkdir(parents=True)
    monkeypatch.setenv("AGNO_SANDBOX_WORKSPACE", str(tmp_path / "workspace"))
    started = []

    async def harness(directory, request, *rest):
        started.append(request["_sandbox_cwd"])
        return {"type": "execution_finished"}

    monkeypatch.setattr(runtime, "_execute_harness", harness)
    request = dict(sdk="fixture", input="inspect", agent_id="a", session_id="s", run_id="r")
    for config in ({}, {"repository": {**SPEC, "branch": "other"}}):
        await runtime._execute(directory, {**request, "config": config})
    assert len(started) == 2


def test_with_no_branch_named_the_repository_default_branch_is_cloned(tmp_path, local_repository):
    source, sha, _, git = local_repository
    # The repository's default branch is not called main.
    git("branch", "-m", "trunk")
    listed = {"url": SPEC["url"]}
    assert repository.validate_repository(listed) == {"url": SPEC["url"], "branch": None}
    assert Repository(SPEC["url"]).branch is None
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    state = repository._prepare([listed], workspace, native)
    target = workspace / "application"
    assert state["repositories"] == [{"url": SPEC["url"], "path": str(target), "commit": sha, "branch": "trunk"}]
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=target) == "trunk"
    assert f"{target} is {SPEC['url']} on branch trunk" in repository.agent_note(state)
    # A branch that is named is still the one cloned, and one that does not exist is noted, not guessed.
    other = repository._prepare([{**SPEC, "branch": "main"}], tmp_path / "other", tmp_path / "other-native")
    assert "commit" not in other["repositories"][0] and other["repositories"][0]["error"]


def test_an_agent_sends_no_branch_when_none_is_named():
    from agno.agents.claude import ClaudeAgent
    from agno.sandbox._harness import _execution
    from agno.sandbox.docker import DockerSandbox

    agent = ClaudeAgent(sandbox=DockerSandbox(image="fixture"), repository=Repository(SPEC["url"]))
    assert _execution(agent, "inspect", {})["config"]["repository"] == {"url": SPEC["url"], "branch": None}


# ----------------------------------------------------------------- found in review


def test_a_clone_url_ending_in_dot_git_is_the_same_repository():
    plain = Repository("https://github.com/example/application")
    for url in ("https://github.com/example/application.git", "https://github.com/example/application/"):
        listed = Repository(url)
        assert listed == plain and listed.slug == "example/application"
        assert repository.validate_repository({"url": url})["url"] == plain.url
    assert repository.directory_names([{"url": plain.url}]) == ["application"]
    assert repository.ready_repositories(plain, [Repository(plain.url + ".git")]) == [plain]


@pytest.mark.parametrize(
    "remote, shown",
    [
        ("https://x-access-token:secret@github.com/acme/web.git", "https://github.com/acme/web.git"),
        ("git@github.com:acme/web.git", "git@github.com:acme/web.git"),
        # git accepts this; a URL parser does not. It must not raise, and what is shown holds no user name.
        ("ssh://git@github.com:acme/web.git", "github.com:acme/web.git"),
        ("https://user:secret@[bad/acme", "[bad/acme"),
    ],
)
def test_credentials_are_removed_from_any_remote_and_nothing_raises(remote, shown):
    assert repository.without_credentials(remote) == shown
    assert "secret" not in repository.without_credentials(remote)


def test_a_clone_made_in_the_workspace_itself_is_reported(tmp_path, local_repository):
    source, sha, _, git = local_repository
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    git("clone", "--quiet", "file://" + str(source), ".", cwd=workspace)
    assert repository._workspace_repositories(workspace) == [
        {"path": str(workspace), "commit": sha, "branch": "main", "url": "file://" + str(source)}
    ]


def test_a_report_that_fails_after_the_turn_does_not_lose_the_turn(tmp_path, monkeypatch):
    from agno.sandbox import runtime

    def broken(workspace, budget=None):
        raise RuntimeError("the report met something it did not expect")

    monkeypatch.setattr(repository, "_workspace_repositories", broken)
    result = {"type": "execution_finished", "run": {"content": "the answer"}}
    runtime._report_workspace(result)
    assert result == {"type": "execution_finished", "run": {"content": "the answer"}}
    # A turn that ended in an error of its own gets no report.
    failed = {"type": "execution_error", "error": "boom"}
    runtime._report_workspace(failed)
    assert failed == {"type": "execution_error", "error": "boom"}


def test_the_report_stops_when_its_own_time_is_up(tmp_path, local_repository, monkeypatch):
    _, _, _, git = local_repository
    workspace = tmp_path / "workspace"
    repository._prepare([SPEC], workspace, tmp_path / "runtime/native")
    assert repository._workspace_repositories(workspace, budget=0) == []
    assert len(repository._workspace_repositories(workspace)) == 1


def test_a_branch_that_does_not_exist_is_said_as_that_and_not_as_a_token_problem(
    tmp_path, monkeypatch, local_repository
):
    workspace, native = tmp_path / "workspace", tmp_path / "runtime/native"
    wrong = {**SPEC, "branch": "nope"}
    for token in (None, "a-token"):
        if token:
            monkeypatch.setenv("GH_TOKEN", token)
        state = repository._prepare([wrong], workspace / str(bool(token)), native / str(bool(token)))
        reason = state["repositories"][0]["error"]
        assert "nope" in reason and "not found" in reason, reason
        assert "private or missing" not in reason and "token" not in reason


def test_a_repository_that_is_not_there_is_still_said_as_private_or_missing(tmp_path, monkeypatch, local_repository):
    real = repository.subprocess.run
    said = iter(
        [
            "remote: Repository not found.\nfatal: repository 'https://github.com/example/application/' not found",
            "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
        ]
    )

    def refused(args, **kwargs):
        if "clone" in args:
            return subprocess.CompletedProcess(args, 128, "", next(said))
        return real(args, **kwargs)

    monkeypatch.setattr(repository.subprocess, "run", refused)
    for name in ("first", "second"):
        state = repository._prepare([SPEC], tmp_path / name / "workspace", tmp_path / name / "native")
        assert state["repositories"][0]["error"] == "it is private or missing, or the sandbox's token does not reach it"


def clone_answers(monkeypatch, with_token, without_token):
    """Make git clone fail with these words: with the token, then on the try without it. None lets it clone."""
    real = repository.subprocess.run
    clones = []

    def answered(args, **kwargs):
        if "clone" not in args:
            return real(args, **kwargs)
        signed_in = int(kwargs["env"]["GIT_CONFIG_COUNT"]) == 4
        clones.append("with the token" if signed_in else "without it")
        said = with_token if signed_in else without_token
        return real(args, **kwargs) if said is None else subprocess.CompletedProcess(args, 128, "", said)

    monkeypatch.setattr(repository.subprocess, "run", answered)
    return clones


BRANCH = "fatal: Remote branch main not found in upstream origin"
SIGN_IN = "fatal: could not read Username for 'https://github.com': terminal prompts disabled"
REJECTED = "fatal: Authentication failed for 'https://github.com/example/application/'"
FORBIDDEN = "fatal: unable to access 'https://github.com/example/application/': The requested URL returned error: 403"
PRIVATE = "it is private or missing, or the sandbox's token does not reach it"


@pytest.mark.parametrize(
    "with_token, without_token, reason",
    [
        # A private repository and a wrong branch: without the token git only asks for a sign-in.
        (BRANCH, SIGN_IN, BRANCH),
        # A public repository and a wrong branch: the same answer both times.
        (BRANCH, BRANCH, BRANCH),
        # A rejected token and a wrong branch: the try without the token says what is really wrong.
        (REJECTED, BRANCH, BRANCH),
        # A rejected token and a private repository.
        (REJECTED, SIGN_IN, PRIVATE),
        # A token an organisation does not allow, on a private repository: git's own words are kept.
        (FORBIDDEN, SIGN_IN, FORBIDDEN),
    ],
)
def test_the_reason_kept_is_the_true_one(tmp_path, monkeypatch, local_repository, with_token, without_token, reason):
    monkeypatch.setenv("GH_TOKEN", "a-token")
    clones = clone_answers(monkeypatch, with_token, without_token)
    state = repository._prepare([SPEC], tmp_path / "workspace", tmp_path / "runtime/native")
    assert clones == ["with the token", "without it"]
    assert state["repositories"][0]["error"] == reason


@pytest.mark.parametrize("with_token", [REJECTED, FORBIDDEN, "fatal: unable to access: Could not resolve host"])
def test_a_public_repository_is_cloned_without_the_token_when_the_token_fails(
    tmp_path, monkeypatch, local_repository, with_token
):
    monkeypatch.setenv("GH_TOKEN", "a-token")
    clones = clone_answers(monkeypatch, with_token, None)
    state = repository._prepare([SPEC], tmp_path / "workspace", tmp_path / "runtime/native")
    assert clones == ["with the token", "without it"] and state["repositories"][0]["commit"]


def test_git_that_ran_out_of_time_is_not_tried_again(tmp_path, monkeypatch, local_repository):
    monkeypatch.setenv("GH_TOKEN", "a-token")
    real = repository.subprocess.run
    clones = []

    def slow(args, **kwargs):
        if "clone" in args:
            clones.append(args)
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        return real(args, **kwargs)

    monkeypatch.setattr(repository.subprocess, "run", slow)
    state = repository._prepare([SPEC], tmp_path / "workspace", tmp_path / "runtime/native")
    assert len(clones) == 1 and "was stopped" in state["repositories"][0]["error"]


def test_a_retry_that_runs_out_of_time_keeps_the_first_reason(tmp_path, monkeypatch, local_repository):
    monkeypatch.setenv("GH_TOKEN", "a-token")
    real = repository.subprocess.run

    def answered(args, **kwargs):
        if "clone" not in args:
            return real(args, **kwargs)
        if int(kwargs["env"]["GIT_CONFIG_COUNT"]) == 4:
            return subprocess.CompletedProcess(args, 128, "", BRANCH)
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(repository.subprocess, "run", answered)
    state = repository._prepare([SPEC], tmp_path / "workspace", tmp_path / "runtime/native")
    assert state["repositories"][0]["error"] == BRANCH


def test_git_is_asked_in_one_language(monkeypatch):
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    assert repository._git_environment(None)["LC_ALL"] == "C"


def test_a_storing_git_helper_cannot_put_the_token_in_a_checkpoint(tmp_path, monkeypatch):
    from agno.sandbox.checkpoint import CheckpointArchive
    from agno.sandbox.transfer import DEFAULT_NATIVE_EXCLUSIONS

    for name in repository.TOKEN_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GH_TOKEN", "a-token")
    workspace, native = tmp_path / "workspace", tmp_path / "native"
    workspace.mkdir()
    repository.git_sign_in(native)
    env = {"PATH": os.environ["PATH"], "HOME": str(native), "GIT_CONFIG_NOSYSTEM": "1", "GH_TOKEN": "a-token"}
    # An image, or the agent, also sets a helper that stores what it is given. git hands it the token.
    subprocess.run(["git", "config", "--global", "--add", "credential.helper", "store"], env=env, check=True)
    approved = "protocol=https\nhost=github.com\nusername=x-access-token\npassword=a-token\n\n"
    subprocess.run(["git", "credential", "approve"], input=approved, env=env, text=True, check=True)
    assert "a-token" in (native / ".git-credentials").read_text()
    archive = tmp_path / "checkpoint.tar"
    CheckpointArchive().capture(
        {"workspace": workspace, "native": native}, archive, state={}, exclude=DEFAULT_NATIVE_EXCLUSIONS
    )
    restored = tmp_path / "restored"
    CheckpointArchive().restore(archive, restored)
    assert (restored / "native" / ".gitconfig").is_file()
    assert not (restored / "native" / ".git-credentials").exists()
    assert all("a-token" not in path.read_text(errors="replace") for path in restored.rglob("*") if path.is_file())


def credential(home, extra_env):
    """What git is given for github.com with this home, as the agent's own git would ask."""
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
    done = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        env={**env, **extra_env},
        capture_output=True,
        text=True,
    )
    return dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)


@pytest.mark.parametrize("variable", ["GH_TOKEN", "GITHUB_TOKEN", "GITHUB_READ_TOKEN"])
def test_the_agents_own_git_is_given_the_sandbox_token(tmp_path, monkeypatch, variable):
    for name in repository.TOKEN_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "native"
    monkeypatch.setenv(variable, "a-token")
    repository.git_sign_in(home)
    repository.git_sign_in(home)
    config = (home / ".gitconfig").read_text()
    # One line, set once, and the token is not in it.
    assert config.count("helper") == 1 and "a-token" not in config
    assert credential(home, {variable: "a-token"}) == {
        "protocol": "https",
        "host": "github.com",
        "username": "x-access-token",
        "password": "a-token",
    }
    # It answers for github.com only, and with the token of the moment.
    assert credential(home, {variable: "a-newer-token"})["password"] == "a-newer-token"
    other = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=example.com\n\n",
        env={"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"},
        capture_output=True,
        text=True,
    )
    assert "a-token" not in other.stdout


def test_a_token_that_can_write_is_asked_for_before_one_that_only_reads(tmp_path, monkeypatch):
    home = tmp_path / "native"
    monkeypatch.setenv("GITHUB_READ_TOKEN", "read-only")
    repository.git_sign_in(home)
    assert credential(home, {"GITHUB_READ_TOKEN": "read-only", "GH_TOKEN": "can-write"})["password"] == "can-write"


def test_with_no_token_git_is_left_as_it_is(tmp_path, monkeypatch):
    for name in repository.TOKEN_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    repository.git_sign_in(tmp_path / "native")
    assert not (tmp_path / "native" / ".gitconfig").exists()


def test_a_url_listed_twice_at_different_branches_is_refused_and_at_one_branch_kept_once():
    from agno.agents.claude import ClaudeAgent

    url = "https://github.com/acme/platform"
    with pytest.raises(ValueError, match="listed twice, at branch default and at branch dev"):
        repository.ready_repositories(Repository(url), [Repository("https://github.com/ACME/Platform", "dev")])
    with pytest.raises(ValueError, match="listed twice"):
        ClaudeAgent(id="engineer", repositories=[Repository(url, "main"), Repository(url, "dev")])
    # The single repository goes first, and the same repository at the same branch is kept once.
    ready = repository.ready_repositories(
        Repository(url, "main"), [Repository("https://github.com/acme/web"), Repository(url, "main")]
    )
    assert [(item.url, item.branch) for item in ready] == [(url, "main"), ("https://github.com/acme/web", None)]


def test_repository_is_deprecated_and_repositories_without_a_sandbox_are_said_to_do_nothing(monkeypatch):
    from agno.agents.claude import ClaudeAgent

    logged = []
    monkeypatch.setattr("agno.agents.base.log_warning", logged.append)
    ClaudeAgent(id="old", repository=Repository("https://github.com/acme/platform"))
    assert logged == [
        "ClaudeAgent 'old': repository= is deprecated; use repositories=[Repository(...)]. It is merged in as the "
        "first item.",
        "ClaudeAgent 'old': repository= and repositories= are used only with sandbox=. Without a sandbox, nothing is cloned.",
    ]
    logged.clear()
    ClaudeAgent(id="plain")
    assert logged == []


def test_a_repository_that_was_not_cloned_is_logged_on_the_host(monkeypatch):
    from agno.sandbox import postgres

    logged = []
    monkeypatch.setattr(postgres, "log_warning", logged.append)
    failed = [{"url": "https://github.com/acme/private", "error": "it is private or missing"}]
    metadata = postgres._repository_metadata(
        {"repositories_not_cloned": failed}, {"agent_id": "engineer", "run_id": "run-1"}
    )
    assert metadata == {"repositories_not_cloned": failed}
    assert logged == [
        "Sandboxed agent engineer run run-1: https://github.com/acme/private was not cloned: it is private or "
        "missing. The turn went on without it."
    ]


def test_scoped_worker_uses_only_the_review_token_for_clone_and_later_git(tmp_path, monkeypatch, local_repository):
    import os

    from agno.sandbox import SandboxEnv, runtime
    from agno.sandbox.base import _identity

    _, _, calls, _ = local_repository
    inherited = dict.fromkeys(repository.TOKEN_VARIABLES, "inherited-write")
    override = SandboxEnv(
        "review", lambda: {"GH_TOKEN": "review-secret", "GITHUB_READ_TOKEN": None, "GITHUB_TOKEN": None}
    )
    values = _identity("review", "coder", 1, override._resolve(inherited))
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(os, "environ", runtime._worker_env())
    assert "GITHUB_READ_TOKEN" not in os.environ and "GITHUB_TOKEN" not in os.environ
    repository._prepare([SPEC], tmp_path / "workspace", tmp_path / "runtime/native")
    header = "Authorization: Basic " + base64.b64encode(b"x-access-token:review-secret").decode()
    assert header in calls[0][1]["env"].values()
    assert repository._token(os.environ, repository.AGENT_TOKEN_VARIABLES) == "review-secret"
