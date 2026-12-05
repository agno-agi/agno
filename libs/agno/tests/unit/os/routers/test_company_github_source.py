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


@pytest.mark.asyncio
@pytest.mark.parametrize("async_tools", [False, True])
async def test_an_agent_adds_reads_and_proposes_from_a_github_source(tmp_path, github, async_tools):
    from agno.db.sqlite import AsyncSqliteDb
    from agno.run.base import RunContext
    from agno.tools.company import CompanyTools

    db_file = str(tmp_path / "github.db")
    db = SqliteDb(db_file=db_file)
    goal = CompanyManager(db).create(name="SDK")
    tools = CompanyTools(AsyncSqliteDb(db_file=db_file) if async_tools else db)
    context = RunContext(run_id="run", session_id="session")

    async def call(name, **arguments):
        arguments = {**arguments, "_agno_run_context": context}
        if async_tools:
            return json.loads(await getattr(tools, "a" + name)(**arguments))
        return json.loads(getattr(tools, name)(**arguments))

    agent = SimpleNamespace(id="superagent")
    config = {"kinds": ["issues"], "days": 30}
    added = await call(
        "add_goal_source", goal_id=goal["id"], reference=REPOSITORY, type="github", config=config, _agno_agent=agent
    )
    assert added["type"] == "github" and "credential_ref" not in added
    assert added["config"] == {**config, "metadata": {"agent_id": "superagent", "run_id": "run"}}
    again = await call(
        "add_goal_source", goal_id=goal["id"], reference=REPOSITORY, type="github", config=config, _agno_agent=agent
    )
    assert again["id"] == added["id"]
    with pytest.raises(PermissionError, match="require a human"):
        await call("add_goal_source", goal_id=goal["id"], reference=str(tmp_path), type="markdown", _agno_agent=agent)

    listed = await call("list_goal_sources", goal_id=goal["id"])
    assert listed["data"][0]["readable"] is True and listed["data"][0]["checkout_supported"] is False
    index = await call("read_goal_source", source_id=added["id"])
    assert [entry["path"] for entry in index["data"]] == ["issues/1"]
    read = await call("read_goal_source", source_id=added["id"], path="issues/1")
    proposal = dict(
        source_id=added["id"],
        title="Fix the crash on start",
        brief="Find and fix the crash reported in the issue.",
        proposal_key="issues/1",
        evidence_links=[read["link"]],
        evidence_hashes={read["link"]: read["content_hash"]},
    )
    task = await call("intake_goal_source", **proposal)
    assert task["status"] == "backlog"
    assert task["evidence"][0]["link"] == "https://github.com/acme/app/issues/1"
    # The same issue proposed again is the same Task.
    context.run_id = "later-run"
    read = await call("read_goal_source", source_id=added["id"], path="issues/1")
    repeat = await call("intake_goal_source", **{**proposal, "title": "Crash on start, again"})
    assert repeat["id"] == task["id"]
    rows, total = CompanyManager(db).list_tasks(goal_id=goal["id"])
    assert total == 1
    db.close()
