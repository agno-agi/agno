"""The start-up report of what a sandbox's GitHub token reaches. GitHub is never called."""

import asyncio
import threading
import time

import pytest

from agno.sandbox import Repository, repository
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.fixture import FixtureAgent
from agno.sandbox.postgres import unsaved_note

PLATFORM = Repository("https://github.com/acme/platform")
WEBSITE = Repository("https://github.com/acme/website", branch="dev")
PRIVATE = Repository("https://github.com/acme/private")


def agent(agent_id, env=None, **kwargs):
    sandbox = DockerSandbox("unused", env={"AGNO_SANDBOX_TEST_RUNTIME": "1", **(env or {})})
    return FixtureAgent(id=agent_id, sandbox=sandbox, **kwargs)


@pytest.fixture
def github(monkeypatch):
    """GitHub as these tests need it: who a token is, and what git is told for a clone and for a push."""
    asked = []

    def user(path, token, timeout=10):
        asked.append((path, token))
        return (200, {"login": "octo"}) if token == "good" else (401, {})

    def advertised(slug, service, token, timeout=10):
        asked.append((slug, service, token))
        if token not in (None, "good"):
            return 401
        if slug == "acme/platform":
            return 200 if service == "upload-pack" or token == "good" else 401
        if slug == "acme/website":
            # A token that reads and may not write: the push is refused, whatever the account may do.
            return 200 if service == "upload-pack" else 403
        return 404 if token else 401

    monkeypatch.setattr(repository, "_github_get", user)
    monkeypatch.setattr(repository, "_git_advertised", advertised)
    return asked


def logged(monkeypatch, agents, use_async=True):
    lines = []
    for level in ("info", "error", "debug"):
        monkeypatch.setattr(f"agno.utils.log.log_{level}", lambda text, level=level: lines.append((level, text)))
    if use_async:
        asyncio.run(repository.alog_access(agents))
    else:
        repository.log_access(agents)
    return lines


def test_the_sync_report_logs_what_the_async_one_does(monkeypatch, github):
    agents = [agent("claude-1", {"GH_TOKEN": "good"}, repositories=[PLATFORM, WEBSITE, PRIVATE])]
    assert logged(monkeypatch, agents, use_async=False) == logged(monkeypatch, agents)


def test_a_token_is_reported_with_what_it_can_do_with_each_listed_repository(monkeypatch, github):
    lines = logged(monkeypatch, [agent("claude-1", {"GH_TOKEN": "good"}, repositories=[PLATFORM, WEBSITE, PRIVATE])])
    assert lines == [
        ("info", "Coding agent claude-1: GitHub token accepted (account octo)."),
        ("info", "Coding agent claude-1: acme/platform can be cloned and pushed to."),
        # A token that only reads is a working setup.
        ("info", "Coding agent claude-1: acme/website can be cloned. The token cannot push to it."),
        (
            "error",
            "Coding agent claude-1: acme/private cannot be cloned with the sandbox's token (private or missing). "
            "A sandbox starts without it.",
        ),
    ]
    assert "good" not in str(lines)


def test_with_no_list_the_token_itself_is_reported(monkeypatch, github):
    assert logged(monkeypatch, [agent("claude-1", {"GITHUB_READ_TOKEN": "good"})]) == [
        ("info", "Coding agent claude-1: GitHub token accepted (account octo).")
    ]


def test_no_token_is_a_working_setup_and_is_said_quietly(monkeypatch, github):
    lines = logged(monkeypatch, [agent("claude-1", repositories=[PLATFORM, PRIVATE])])
    assert lines == [
        (
            "info",
            "Coding agent claude-1: no GitHub token in the sandbox (GITHUB_READ_TOKEN, GH_TOKEN or GITHUB_TOKEN). Public "
            "repositories can be cloned; nothing can be pushed.",
        ),
        ("info", "Coding agent claude-1: acme/platform can be cloned."),
        ("info", "Coding agent claude-1: acme/private cannot be cloned without a token. A sandbox starts without it."),
    ]


def test_a_rejected_token_is_an_error_and_a_public_repository_still_clones(monkeypatch, github):
    lines = logged(monkeypatch, [agent("claude-1", {"GH_TOKEN": "expired"}, repository=PLATFORM)])
    assert lines == [
        (
            "error",
            "Coding agent claude-1: GitHub rejected the sandbox's token. Only public repositories can be cloned.",
        ),
        ("info", "Coding agent claude-1: acme/platform can be cloned. The token cannot push to it."),
    ]
    assert "expired" not in str(lines)


def test_agents_that_share_a_token_and_a_list_are_reported_once(monkeypatch, github):
    shared = {"GH_TOKEN": "good"}
    lines = logged(
        monkeypatch,
        [agent("claude-1", shared, repository=PLATFORM), agent("codex-1", shared, repository=PLATFORM)],
    )
    assert lines == [
        ("info", "Coding agents claude-1, codex-1: GitHub token accepted (account octo)."),
        ("info", "Coding agents claude-1, codex-1: acme/platform can be cloned and pushed to."),
    ]
    # One question about the token, one for the clone and one for the push.
    assert len(github) == 3


def test_github_being_unreachable_fails_nothing(monkeypatch):
    def down(*args):
        raise OSError("no route")

    monkeypatch.setattr(repository, "_github_get", down)
    monkeypatch.setattr(repository, "_git_advertised", down)
    lines = logged(monkeypatch, [agent("claude-1", {"GH_TOKEN": "good"}, repository=PLATFORM)])
    assert [level for level, _ in lines] == ["debug", "debug"]


def test_what_a_person_is_told_when_a_turns_files_were_not_saved():
    reason = "the sandbox's files are over the limit of 1 GiB that can be saved"
    assert unsaved_note(reason, first_turn=False) == (
        "This turn's files were not saved: the sandbox's files are over the limit of 1 GiB that can be saved. "
        "The next message in this conversation starts from the files, and the agent's memory of the work, as "
        "they were before this turn. Anything already pushed or sent elsewhere is unaffected."
    )
    assert "starts from a new sandbox: this was the conversation's first turn." in unsaved_note(reason, True)


def test_a_listed_clone_url_ending_in_dot_git_is_asked_about_by_its_name(monkeypatch, github):
    listed = Repository("https://github.com/acme/platform.git")
    lines = logged(monkeypatch, [agent("claude-1", {"GH_TOKEN": "good"}, repository=listed)])
    assert lines[1] == ("info", "Coding agent claude-1: acme/platform can be cloned and pushed to.")
    assert ("acme/platform", "upload-pack", "good") in github


def test_the_push_line_is_about_the_token_the_agents_own_git_uses(monkeypatch):
    """With two tokens set, the clone step uses the read token and the agent's git pushes with the other."""
    asked = []

    def user(path, token, timeout=10):
        return (200, {"login": "reader" if token == "read" else "writer"})

    def advertised(slug, service, token, timeout=10):
        asked.append((service, token))
        return 200 if service == "upload-pack" or token == "write" else 403

    monkeypatch.setattr(repository, "_github_get", user)
    monkeypatch.setattr(repository, "_git_advertised", advertised)
    env = {"GITHUB_READ_TOKEN": "read", "GH_TOKEN": "write"}
    lines = logged(monkeypatch, [agent("claude-1", env, repository=PLATFORM)])
    assert lines == [
        ("info", "Coding agent claude-1: GitHub token accepted (account reader)."),
        (
            "info",
            "Coding agent claude-1: a second GitHub token, the one its own git pushes with, is accepted "
            "(account writer).",
        ),
        ("info", "Coding agent claude-1: acme/platform can be cloned and pushed to."),
    ]
    assert asked == [("upload-pack", "read"), ("receive-pack", "write")]
    assert "read" not in str([text for _, text in lines]).replace("reader", "") and "write" not in str(lines).replace(
        "writer", ""
    )


@pytest.mark.asyncio
async def test_a_report_that_fails_is_logged_and_never_raised(monkeypatch):
    from agno.os.app import AgentOS

    class Failing:
        def _sandboxed_agents(self):
            raise RuntimeError("registry unavailable")

    warned = []
    monkeypatch.setattr("agno.os.app.log_warning", warned.append)
    await AgentOS._alog_repository_access(Failing())  # type: ignore[arg-type]
    assert warned == ["Could not report what the sandboxes' GitHub tokens reach: registry unavailable"]


def test_the_report_asks_github_with_a_short_timeout_and_stops_when_told(monkeypatch):
    timeouts = []

    def answered(*args):
        timeouts.append(args[-1])
        return (200, {"login": "octo"}) if args[0] == "/user" else 200

    monkeypatch.setattr(repository, "_github_get", answered)
    monkeypatch.setattr(repository, "_git_advertised", answered)
    repository._access_lines("Coding agent claude-1", "good", [PLATFORM, WEBSITE])
    assert timeouts and set(timeouts) == {repository._REPORT_HTTP_SECONDS}
    # Told to stop, it asks GitHub nothing more.
    timeouts.clear()
    stop = threading.Event()
    stop.set()
    assert repository._access_lines("Coding agent claude-1", "good", [PLATFORM, WEBSITE], stop=stop) == []
    assert timeouts == []


def test_cancelling_the_report_stops_the_requests_it_has_not_made(monkeypatch):
    asked = []
    started = threading.Event()

    def slow(*args):
        asked.append(args[0])
        started.set()
        time.sleep(0.3)
        return 200

    monkeypatch.setattr(repository, "_github_get", lambda *args: (200, {}))
    monkeypatch.setattr(repository, "_git_advertised", slow)
    many = [Repository(f"https://github.com/acme/repo-{number}") for number in range(5)]

    async def cancel_during_the_first_request():
        task = asyncio.create_task(repository.alog_access([agent("claude-1", {}, repositories=many)]))
        await asyncio.to_thread(started.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Let the request that was running finish, then see that no other one began.
        await asyncio.sleep(0.8)

    asyncio.run(cancel_during_the_first_request())
    assert asked == ["acme/repo-0"]
