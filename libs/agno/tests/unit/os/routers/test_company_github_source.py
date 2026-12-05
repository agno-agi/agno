"""A GitHub Source reads a repository's issues and pull requests through GitHub's REST API."""

import json
from types import SimpleNamespace

import httpx
import pytest

from agno.company import Source
from agno.company import github_source as reader
from agno.company.manager import CompanyManager
from agno.company.sources import browse_source, read_source
from agno.db.schemas.sources import validate_source_fields
from agno.db.sqlite import SqliteDb

REPOSITORY = "acme/app"
NEXT = "https://api.github.com/repositories/1/issues?state=open&per_page=100&after=cursor&page=2"


def item(number, title="Crash on start", pull_request=False, labels=("bug",), state="open", body="It crashes."):
    kind = "pull" if pull_request else "issues"
    row = {
        "number": number,
        "title": title,
        "state": state,
        "body": body,
        "labels": [{"name": label} for label in labels],
        "updated_at": "2026-12-01T00:00:00Z",
        "html_url": f"https://github.com/{REPOSITORY}/{kind}/{number}",
    }
    if pull_request:
        row["pull_request"] = {"url": f"https://api.github.com/repos/{REPOSITORY}/pulls/{number}"}
    return row


@pytest.fixture
def github(monkeypatch):
    """Serve GitHub from memory through httpx's own request handling, and record each request."""
    served = SimpleNamespace(requests=[], pages=[[item(1), item(2, "Add retries", pull_request=True)]], items={})

    def handler(request):
        served.requests.append(request)
        if request.url.path.endswith("/issues"):
            page = int(request.url.params.get("page", 1))
            headers = {"link": f'<{NEXT}>; rel="next"'} if page < len(served.pages) else {}
            return httpx.Response(200, json=served.pages[page - 1], headers=headers)
        number = int(request.url.path.rsplit("/", 1)[1])
        found = served.items.get(number) or next(
            (row for rows in served.pages for row in rows if row["number"] == number), None
        )
        return httpx.Response(200, json=found) if found else httpx.Response(404, json={"message": "Not Found"})

    served.handler = handler
    client = httpx.Client(transport=httpx.MockTransport(lambda request: served.handler(request)))
    monkeypatch.setattr(reader.httpx, "get", client.get)
    reader._listing.cache_clear()
    yield served
    reader._listing.cache_clear()


def source(**fields):
    return {"id": "source", "type": "github", "reference": REPOSITORY, "credential_ref": None, "config": {}, **fields}


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"kinds": ["issues"]},
        {"kinds": ["issues", "pull_requests"], "state": "all", "labels": ["bug", "good first issue"], "days": 30},
    ],
)
def test_declaration_accepts_a_repository_and_its_config(config):
    declared = Source(type="github", reference="agno-agi/agno", credential_ref="GITHUB_READ_TOKEN", config=config)
    assert declared.type == "github"


@pytest.mark.parametrize(
    "fields",
    [
        {"reference": "https://github.com/acme/app"},
        {"reference": "acme"},
        {"reference": "acme/.."},
        {"reference": "acme/app/issues"},
        {"config": {"paths": ["README.md"]}},
        {"config": {"kinds": []}},
        {"config": {"kinds": ["discussions"]}},
        {"config": {"kinds": "issues"}},
        {"config": {"state": "merged"}},
        {"config": {"labels": ["bug,ui"]}},
        {"config": {"labels": "bug"}},
        {"config": {"days": 0}},
        {"config": {"days": True}},
        {"config": {"days": "7"}},
    ],
)
def test_validation_refuses_what_the_reader_cannot_use(fields):
    with pytest.raises(ValueError):
        validate_source_fields({"type": "github", "reference": REPOSITORY, **fields})


def test_index_lists_recent_open_items_and_follows_the_next_page_as_given(github):
    github.pages = [[item(1), item(2, "Add retries", pull_request=True)], [item(3, "Docs typo", labels=())]]
    page = browse_source(source(), "run")
    assert [entry["path"] for entry in page["data"]] == ["issues/1", "pull/2", "issues/3"]
    assert page["data"][1] == {
        "path": "pull/2",
        "link": "https://github.com/acme/app/pull/2",
        "title": "Add retries",
        "state": "open",
        "labels": ["bug"],
        "updated_at": "2026-12-01T00:00:00Z",
    }
    assert page["total_count"] == 3 and page["next_offset"] is None and "note" not in page
    first, second = github.requests
    assert first.url.path == "/repos/acme/app/issues"
    assert {key: first.url.params[key] for key in ("state", "sort", "direction", "per_page")} == {
        "state": "open",
        "sort": "updated",
        "direction": "desc",
        "per_page": "100",
    }
    assert "labels" not in first.url.params and first.url.params["since"].endswith("Z")
    assert first.headers["x-github-api-version"] == reader.API_VERSION
    # The next page keeps the query GitHub put in its address.
    assert str(second.url) == NEXT


def test_index_window_filters_and_title_pattern(github):
    config = {"kinds": ["issues"], "state": "closed", "labels": ["bug", "ui"], "days": 30}
    page = browse_source(source(config=config), "run")
    assert [entry["path"] for entry in page["data"]] == ["issues/1"]
    sent = github.requests[0].url.params
    assert sent["state"] == "closed" and sent["labels"] == "bug,ui"
    assert browse_source(source(), "run", pattern="*RETRIES*")["data"][0]["path"] == "pull/2"
    assert browse_source(source(), "run", pattern="*nothing*")["total_count"] == 0


def test_index_stops_at_the_page_limit_and_says_so(github):
    github.pages = [[item(page)] for page in range(1, reader.MAX_PAGES + 3)]
    page = browse_source(source(), "run")
    assert page["total_count"] == reader.MAX_PAGES == len(github.requests)
    assert "more matching items" in page["note"]


def test_one_run_lists_once_and_the_next_run_lists_again(github):
    browse_source(source(), "run", limit=1)
    browse_source(source(), "run", offset=1, limit=1)
    assert len(github.requests) == 1
    browse_source(source(), "next-run")
    assert len(github.requests) == 2


def test_read_returns_title_state_labels_and_body_with_the_web_link(github):
    github.items[7] = item(7, labels=("ui", "bug"))
    read = browse_source(source(), "run", path="issues/7")
    assert read["link"] == "https://github.com/acme/app/issues/7"
    assert read["content"] == "# Crash on start\n\nIssue #7 in acme/app\nState: open\nLabels: bug, ui\n\nIt crashes."
    assert github.requests[-1].url.path == "/repos/acme/app/issues/7"
    # Evidence read again by its link carries the same hash until the item changes.
    again = read_source(source(), "run", links=[read["link"]])
    assert again[0]["content_hash"] == read["content_hash"]
    github.items[7] = item(7, labels=("ui", "bug"), state="closed")
    assert read_source(source(), "run", links=[read["link"]])[0]["content_hash"] != read["content_hash"]


def test_read_a_pull_request_and_an_item_with_no_body(github):
    github.items[9] = item(9, "Add retries", pull_request=True, labels=(), body=None)
    read = browse_source(source(), "run", path="pull/9")
    assert read["link"] == "https://github.com/acme/app/pull/9"
    assert read["content"] == "# Add retries\n\nPull request #9 in acme/app\nState: open\nLabels: none\n\n"


def test_read_refuses_what_the_source_does_not_cover(github):
    github.items[9] = item(9, pull_request=True)
    with pytest.raises(ValueError, match="does not include pull requests"):
        browse_source(source(config={"kinds": ["issues"]}), "run", path="pull/9")
    with pytest.raises(ValueError, match="issues/<number>"):
        browse_source(source(), "run", path="../other/issues/9")
    with pytest.raises(ValueError, match="not found"):
        browse_source(source(), "run", path="issues/404")


@pytest.mark.parametrize(
    "link",
    [
        "https://github.com/acme/other/issues/1",
        "https://github.com/acme/app/issues/1/../../../other/issues/1",
        "https://github.com/acme/app/issues/1#comment",
        "https://evil.test/acme/app/issues/1",
        "https://github.com/acme/app",
    ],
)
def test_evidence_links_must_be_items_of_this_repository(github, link):
    with pytest.raises(ValueError, match="this Source's repository"):
        read_source(source(), "run", links=[link])
    assert github.requests == []


def test_token_comes_only_from_the_named_environment_variable(github, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ambient")
    browse_source(source(), "run")
    assert "authorization" not in github.requests[-1].headers
    monkeypatch.setenv("ACME_TOKEN", "secret")
    browse_source(source(credential_ref="ACME_TOKEN"), "run")
    assert github.requests[-1].headers["authorization"] == "Bearer secret"
    monkeypatch.delenv("ACME_TOKEN")
    with pytest.raises(ValueError, match="ACME_TOKEN is not set"):
        browse_source(source(credential_ref="ACME_TOKEN"), "another-run")


def test_rate_limit_and_failures_are_reported_and_not_remembered(github, monkeypatch):
    limited = httpx.Response(403, json={}, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1796498057"})
    github.handler, served = (lambda request: limited), github.handler
    with pytest.raises(ValueError, match="60 requests an hour.*credential_ref"):
        browse_source(source(), "run")
    monkeypatch.setenv("ACME_TOKEN", "secret")
    with pytest.raises(ValueError, match="rate limit reached until [0-9:]+ UTC$"):
        browse_source(source(credential_ref="ACME_TOKEN"), "run")
    github.handler = lambda request: httpx.Response(401, json={})
    with pytest.raises(ValueError, match="rejected the Source's token"):
        browse_source(source(credential_ref="ACME_TOKEN"), "run")
    github.handler = served
    assert browse_source(source(), "run")["total_count"] == 2


class Chat:
    """Super Agent's Company tools on one database, called as a run calls them."""

    def __init__(self, tmp_path, async_tools):
        from agno.db.sqlite import AsyncSqliteDb
        from agno.run.base import RunContext
        from agno.tools.company import CompanyTools

        db_file = str(tmp_path / "github.db")
        self.db = SqliteDb(db_file=db_file)
        self.goal = CompanyManager(self.db).create(name="SDK")
        self.tools = CompanyTools(AsyncSqliteDb(db_file=db_file) if async_tools else self.db)
        self.async_tools = async_tools
        self.context = RunContext(run_id="run", session_id="session")
        self.agent = SimpleNamespace(id="superagent")
        self.runs = 0

    async def call(self, name, **arguments):
        arguments = {**arguments, "_agno_run_context": self.context}
        if self.async_tools:
            return json.loads(await getattr(self.tools, "a" + name)(**arguments))
        return json.loads(getattr(self.tools, name)(**arguments))

    async def add(self, **config):
        return await self.call(
            "add_goal_source",
            goal_id=self.goal["id"],
            reference=REPOSITORY,
            type="github",
            config=config or None,
            _agno_agent=self.agent,
        )

    async def propose(self, source_id, path="issues/1", key="issues/1", title="Fix the crash on start"):
        """Read one item in a new run and propose a Task from it, as a Routine run does."""
        self.runs += 1
        self.context.run_id = f"run-{self.runs}"
        read = await self.call("read_goal_source", source_id=source_id, path=path)
        return await self.call(
            "intake_goal_source",
            source_id=source_id,
            title=title,
            brief="Find and fix what the issue reports.",
            proposal_key=key,
            evidence_links=[read["link"]],
            evidence_hashes={read["link"]: read["content_hash"]},
        )

    def tasks(self):
        return CompanyManager(self.db).list_tasks(goal_id=self.goal["id"], limit=100)[0]


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def chat(request, tmp_path, github):
    value = Chat(tmp_path, request.param)
    yield value
    value.db.close()


@pytest.mark.asyncio
async def test_an_agent_adds_reads_and_proposes_from_a_github_source(tmp_path, chat):
    goal, agent = chat.goal, chat.agent
    config = {"kinds": ["issues"], "days": 30}
    added = await chat.add(**config)
    assert added["type"] == "github" and "credential_ref" not in added
    assert added["config"] == {**config, "metadata": {"agent_id": "superagent", "run_id": "run"}}
    assert added["reads"] == "Open issues of acme/app, updated in the last 30 days."
    assert (await chat.add(**config))["id"] == added["id"]
    with pytest.raises(PermissionError, match="require a human"):
        await chat.call(
            "add_goal_source", goal_id=goal["id"], reference=str(tmp_path), type="markdown", _agno_agent=agent
        )

    listed = await chat.call("list_goal_sources", goal_id=goal["id"])
    assert listed["data"][0]["readable"] is True and listed["data"][0]["checkout_supported"] is False
    assert listed["data"][0]["reads"] == added["reads"]
    index = await chat.call("read_goal_source", source_id=added["id"])
    assert [entry["path"] for entry in index["data"]] == ["issues/1"]
    task = await chat.propose(added["id"])
    assert task["status"] == "backlog" and "note" not in task
    assert task["evidence"][0]["link"] == "https://github.com/acme/app/issues/1"
    # The same issue proposed again is the same Task.
    repeat = await chat.propose(added["id"], title="Crash on start, again")
    assert repeat["id"] == task["id"]
    assert len(chat.tasks()) == 1


@pytest.mark.parametrize(
    "config, sentence",
    [
        ({}, "Open issues and pull requests of acme/app, updated in the last 7 days."),
        (
            {"kinds": ["pull_requests"], "state": "closed", "days": 1},
            "Closed pull requests of acme/app, updated in the last day.",
        ),
        (
            {"kinds": ["issues"], "state": "all", "labels": ["bug", "good first issue"]},
            "Open and closed issues of acme/app labelled bug and good first issue, updated in the last 7 days.",
        ),
    ],
)
def test_a_source_says_what_it_lists(config, sentence):
    assert reader.describe(source(config={**config, "metadata": {"run_id": "run"}})) == sentence


def test_a_window_longer_than_github_can_be_asked_for_lists_every_item(github):
    # GitHub answers a since date before 1970 with an empty list, which would read as a quiet check.
    years = source(config={"days": 36500})
    assert [entry["path"] for entry in browse_source(years, "run")["data"]] == ["issues/1", "pull/2"]
    assert "since" not in github.requests[0].url.params
    assert reader.describe(years) == "Open issues and pull requests of acme/app."
    recent = source(config={"days": 7300})
    browse_source(recent, "run")
    assert github.requests[1].url.params["since"] > "2000"
    assert reader.describe(recent).endswith("updated in the last 7300 days.")
    with pytest.raises(ValueError, match="from 1 to 36500"):
        validate_source_fields({"type": "github", "reference": REPOSITORY, "config": {"days": 36501}})


@pytest.mark.asyncio
async def test_one_issue_is_one_task_whatever_key_or_title_the_proposal_carries(chat, github):
    added = await chat.add()
    first = await chat.propose(added["id"], key="crash-on-start")
    # The issue's title is edited on GitHub: what is read changes, and the proposal is still the same one.
    github.items[1] = item(1, title="Crash on start when the config is empty")
    with pytest.raises(ValueError, match="Proposal evidence changed"):
        await chat.call(
            "intake_goal_source",
            source_id=added["id"],
            title="Fix the crash",
            brief="Fix it.",
            proposal_key="crash-on-start",
            evidence_links=[first["evidence"][0]["link"]],
            evidence_hashes={first["evidence"][0]["link"]: first["evidence"][0]["content_hash"]},
        )
    again = await chat.propose(added["id"], key="empty-config-crash", title="Fix the crash with an empty config")
    assert again["id"] == first["id"]
    # The Task keeps the title and the content hash of the read it was proposed from.
    assert again["title"] == "Fix the crash on start"
    assert again["evidence"] == first["evidence"]
    # Another item is another Task, also under a key that was used before.
    other = await chat.propose(added["id"], path="pull/2", key="crash-on-start", title="Review the retries")
    assert other["id"] != first["id"]
    assert sorted(task["evidence"][0]["link"] for task in chat.tasks()) == [
        "https://github.com/acme/app/issues/1",
        "https://github.com/acme/app/pull/2",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("closed_as", ["done", "cancelled"])
async def test_an_issue_opened_again_after_its_task_closed_is_not_proposed_again(chat, github, closed_as):
    added = await chat.add(state="all")
    task = await chat.propose(added["id"])
    github.items[1] = item(1, state="closed")
    # The Task's own lifecycle is not under test, so its closed status is written as stored.
    with chat.db.db_engine.begin() as connection:
        connection.exec_driver_sql(
            f"UPDATE {chat.db.tasks_table_name} SET status = ? WHERE id = ?", (closed_as, task["id"])
        )
    github.items[1] = item(1, state="open")
    again = await chat.propose(added["id"], title="The crash is back")
    assert again["id"] == task["id"] and again["status"] == closed_as
    assert again["note"].startswith(
        f"This proposal already has a Task, and it is {closed_as}. No new Task was proposed"
    )
    assert [row["status"] for row in chat.tasks()] == [closed_as]


@pytest.mark.asyncio
async def test_an_empty_list_is_a_finished_check_and_a_failed_read_is_an_error(chat, github, monkeypatch):
    from agno.company.routines import _routine_failure

    added = await chat.add(kinds=["issues"], labels=["bug"])
    github.pages = [[]]
    quiet = await chat.call("read_goal_source", source_id=added["id"])
    assert quiet["data"] == [] and quiet["total_count"] == 0 and quiet["next_offset"] is None
    assert quiet["note"] == (
        "No issue or pull request matches right now. This Source lists: "
        "Open issues of acme/app labelled bug, updated in the last 7 days."
    )
    # A title filter that leaves nothing is the caller's own, so the Source adds no note.
    github.pages = [[item(1)]]
    chat.context.run_id = "filtered"
    assert "note" not in await chat.call("read_goal_source", source_id=added["id"], pattern="*no such title*")

    failures = {
        "GitHub rate limit reached": httpx.Response(403, headers={"x-ratelimit-remaining": "0"}),
        "GitHub rejected the Source's token": httpx.Response(401),
        "GitHub repository or item not found": httpx.Response(404),
        "GitHub request failed with status 500": httpx.Response(500),
    }
    for number, (message, response) in enumerate(failures.items()):
        github.handler = lambda request, response=response: response
        chat.context.run_id = f"failed-{number}"
        with pytest.raises(ValueError, match=message) as refused:
            await chat.call("read_goal_source", source_id=added["id"])
        # A Routine run with a failed read is a failed run that carries GitHub's reason.
        tool = {"tool_name": "read_goal_source", "tool_call_error": True, "result": str(refused.value)}
        assert _routine_failure({"tools": [tool]}).startswith("read_goal_source failed: " + message)
    assert _routine_failure({"tools": [{"tool_name": "read_goal_source", "result": json.dumps(quiet)}]}) is None


@pytest.mark.usefixtures("unavailable_manager_docs")
@pytest.mark.parametrize("async_tools", [False, True], ids=["sync", "async"])
def test_a_person_sets_up_a_github_monitor_from_chat(tmp_path, github, async_tools):
    import asyncio

    from tests.unit.os.test_company_policy_path import SCOPES, PolicySystem, company_tools
    from tests.unit.os.test_company_policy_path import chat as person

    system = PolicySystem(tmp_path)
    tools = company_tools(system)
    caller = dict(
        _agno_team=SimpleNamespace(id="superagent"),
        _agno_run_context=person(scopes=[*SCOPES, "sources:read", "sources:write"]),
    )

    def call(name, *args, **arguments):
        if async_tools:
            return json.loads(asyncio.run(getattr(tools, "a" + name)(*args, **arguments)))
        return json.loads(getattr(tools, name)(*args, **arguments))

    created = call(
        "create_company_goal",
        "SDK issues",
        sources=[{"type": "github", "reference": "agno-agi/agno", "config": {"kinds": ["issues"], "labels": ["bug"]}}],
        routines=[
            {"name": "issue-intake", "template": "intake", "cron_expr": "0 9 * * 1-5", "timezone": "Europe/London"},
            {"name": "on-request", "template": "intake"},
        ],
        **caller,
    )
    # The answer says what is checked, when, and whether proposals wait for a person.
    (shown,) = created["sources"]
    assert (shown["type"], shown["reference"]) == ("github", "agno-agi/agno") and "credential_ref" not in shown
    assert shown["reads"] == "Open issues of agno-agi/agno labelled bug, updated in the last 7 days."
    assert created["routines_run"] == {
        "issue-intake": "It runs on the cron schedule 0 9 * * 1-5 (Europe/London).",
        "on-request": "It has no schedule: it runs only when a person starts it.",
    }
    waits = "Auto-accept is on: " if async_tools else "Auto-accept is off: "
    assert all(note.startswith(waits) for note in created["routines_auto_accept"].values()), created
    # No place where proposals are reported is known here, so the answer names none.
    assert "channel" not in json.dumps(created).lower()
    (stored,), total = system.manager.list_sources(goal_id=created["id"])
    assert total == 1 and (stored["type"], stored["reference"], stored["credential_ref"]) == (
        "github",
        "agno-agi/agno",
        None,
    )
    assert {key: value for key, value in stored["config"].items() if key != "metadata"} == {
        "kinds": ["issues"],
        "labels": ["bug"],
    }

    # A Goal that exists takes the Source and the Routine in two calls.
    goal_id = system.manager.create(name="Reviews", user_id="alice")["id"]
    added = call(
        "add_goal_source", goal_id, "agno-agi/agno", type="github", config={"kinds": ["pull_requests"]}, **caller
    )
    assert added["reads"] == "Open pull requests of agno-agi/agno, updated in the last 7 days."
    routine = call(
        "create_goal_routine",
        goal_id,
        "reviews",
        template="intake",
        cron_expr="0 * * * *",
        **{"_agno_run_context": caller["_agno_run_context"]},
    )
    assert routine["runs"] == "It runs on the cron schedule 0 * * * * (UTC)." and "note" not in routine
    assert routine["auto_accept"].startswith(waits)

    # A Source that reads this machine's files is still a person's to add, and no Goal is left behind.
    with pytest.raises(PermissionError, match="require a human"):
        call("create_company_goal", "Local", sources=[{"type": "markdown", "reference": str(tmp_path)}], **caller)
    assert sorted(goal["name"] for goal in system.db.get_goals(limit=10)[0]) == ["Reviews", "SDK issues"]
    # Setting a monitor up reads nothing from GitHub.
    assert github.requests == []
    system.db.close()
