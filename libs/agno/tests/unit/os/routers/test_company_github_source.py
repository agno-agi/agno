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
    reader._fetched.cache_clear()
    yield served
    reader._listing.cache_clear()
    reader._fetched.cache_clear()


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
    declared = Source(type="github", reference="agno-agi/agno", credential_ref="GH_TOKEN", config=config)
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


def test_finding_verification_refreshes_the_next_document_read(github):
    repo = source()
    old = browse_source(repo, "run", path="issues/1")
    github.items[1] = item(1, body="New reproduction details")
    (fresh,) = read_source(repo, "run", links=[old["link"]], fresh=True)
    assert fresh["content_hash"] != old["content_hash"]
    from agno.company.findings import verify_documents

    with pytest.raises(ValueError, match="Finding evidence changed"):
        verify_documents(repo, "run", {old["link"]: old}, [fresh])
    reread = browse_source(repo, "run", path="issues/1")
    assert reread["content_hash"] == fresh["content_hash"]
    assert "New reproduction details" in reread["content"]


def test_index_window_filters_and_title_pattern(github):
    config = {"kinds": ["issues"], "state": "closed", "labels": ["bug", "ui"], "days": 30}
    page = browse_source(source(config=config), "run")
    assert [entry["path"] for entry in page["data"]] == ["issues/1"]
    sent = github.requests[0].url.params
    assert sent["state"] == "closed" and sent["labels"] == "bug,ui"
    assert browse_source(source(), "run", pattern="*RETRIES*")["data"][0]["path"] == "pull/2"
    # A plain word finds the titles that contain it.
    assert [entry["path"] for entry in browse_source(source(), "run", pattern="retries")["data"]] == ["pull/2"]
    assert [entry["path"] for entry in browse_source(source(), "run", pattern="Crash")["data"]] == ["issues/1"]
    assert browse_source(source(), "run", pattern="add")["total_count"] == 1
    assert browse_source(source(), "run", pattern="add?retries")["total_count"] == 1
    # A pattern that leaves nothing says so, and says the Source is not empty.
    unmatched = browse_source(source(), "run", pattern="timeout")
    assert unmatched["data"] == [] and unmatched["note"] == (
        "No title matches 'timeout'. Without a pattern this Source lists 2 items."
    )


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
    # The same run reads the item again from what it fetched, with no request.
    github.items[7] = item(7, labels=("ui", "bug"), state="closed")
    again = read_source(source(), "run", links=[read["link"], read["link"]])
    assert [row["content_hash"] for row in again] == [read["content_hash"]]
    assert len(github.requests) == 1
    # Another run, and a read that asks for the Source as it is now, fetch the changed item.
    assert read_source(source(), "next-run", links=[read["link"]])[0]["content_hash"] != read["content_hash"]
    assert read_source(source(), "run", links=[read["link"]], fresh=True)[0]["content_hash"] != read["content_hash"]
    assert len(github.requests) == 3
    # A fresh read leaves what the run fetched as it was.
    assert read_source(source(), "run", links=[read["link"]])[0]["content_hash"] == read["content_hash"]


def test_a_run_reads_the_items_it_listed_with_no_further_request(github):
    github.pages = [[item(1), item(2, "Add retries", pull_request=True), item(3, "Docs typo", labels=())]]
    index = browse_source(source(), "run")
    reads = [browse_source(source(), "run", path=entry["path"]) for entry in index["data"]]
    assert [read["link"].rsplit("/", 2)[1:] for read in reads] == [["issues", "1"], ["pull", "2"], ["issues", "3"]]
    assert reads[1]["content"].startswith("# Add retries\n\nPull request #2 in acme/app\n")
    read_source(source(), "run", links=[read["link"] for read in reads])
    assert len(github.requests) == 1
    # The list holds pull requests too, and a Source for issues only still refuses to read one.
    with pytest.raises(ValueError, match="does not include pull requests"):
        browse_source(source(config={"kinds": ["issues"]}), "run", path="pull/2")
    # An item the list did not hold costs one request, once.
    github.items[7] = item(7)
    browse_source(source(), "run", path="issues/7")
    browse_source(source(), "run", path="issues/7")
    assert len(github.requests) == 2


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
    # A Source that names no variable sends no token, whatever the environment holds.
    monkeypatch.setenv("GITHUB_TOKEN", "ambient")
    monkeypatch.setenv("GH_TOKEN", "ambient")
    browse_source(source(), "run")
    assert "authorization" not in github.requests[-1].headers
    browse_source(source(credential_ref="GH_TOKEN"), "run")
    assert github.requests[-1].headers["authorization"] == "Bearer ambient"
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

    async def add(self, reference=REPOSITORY, **config):
        return await self.call(
            "add_goal_source",
            goal_id=self.goal["id"],
            reference=reference,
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


@pytest.mark.asyncio
async def test_the_same_repository_and_filters_are_one_source_however_they_are_written(chat):
    added = await chat.add()
    # The defaults written out, the repository in another case, and the lists in another order.
    assert (await chat.add(days=7))["id"] == added["id"]
    assert (await chat.add(kinds=["pull_requests", "issues"], state="open", labels=[]))["id"] == added["id"]
    assert (await chat.add(reference="Acme/App"))["id"] == added["id"]
    # Other filters for the same repository are still refused, in any case.
    for different in ({"days": 30}, {"kinds": ["issues"]}, {"reference": "ACME/app", "labels": ["bug"]}):
        with pytest.raises(ValueError, match="conflicting configuration"):
            await chat.add(**different)
    sources, total = CompanyManager(chat.db).list_sources(goal_id=chat.goal["id"], limit=10)
    assert total == 1 and sources[0]["reference"] == REPOSITORY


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
@pytest.mark.parametrize("finding_first", [False, True])
@pytest.mark.parametrize("write_only", [False, True])
async def test_intake_and_finding_share_one_issue_task(chat, finding_first, write_only):
    from agno.company.routines import _RoutineAuthorization
    from agno.models.message import Message
    from agno.os.authz.provider import AuthorizationContext
    from agno.os.authz.scope_provider import ScopeAuthorizationProvider
    from agno.run.authorization import RunAuthorization

    source_id = (await chat.add())["id"]
    scopes = ["goals:read", "sources:read", "tasks:write", "tasks:read", "findings:write"]
    if not write_only:
        scopes.append("findings:read")
    authority = RunAuthorization(ScopeAuthorizationProvider(), AuthorizationContext(scopes=scopes))
    chat.context.authorization = _RoutineAuthorization(authority, "triage", chat.goal["id"])
    if not finding_first:
        intake = await chat.propose(source_id)
    args = {"source_id": source_id, "path": "issues/1"}
    read = await chat.call("read_goal_source", **args)
    chat.context.messages = [
        Message(role="tool", tool_name="read_goal_source", tool_args=args, content=json.dumps(read))
    ]
    finding = await chat.call(
        "report_goal_finding",
        dedupe_key="crash",
        title="App crashes",
        summary="Crash on launch",
        why_it_matters="Blocks users",
        evidence=[{k: read[k] for k in ("source_id", "link", "content_hash")}],
        proposed_task={"title": "Debug launch", "brief": "Find the cause"},
    )
    if finding_first:
        intake = await chat.propose(source_id)
    (task,) = chat.tasks()
    assert finding["created"] and finding["task_created"] is finding_first
    assert finding["task_id"] == intake["id"] == task["id"]
    if write_only:
        allowed = {"created", "task_created", "id", "goal_id", "task_id"}
        assert set(finding) == (allowed | {"project_id"} if finding_first else allowed)
    assert task["metadata"]["finding_id"] == finding["id"] and task["status"] == "backlog"
    assert task["title"] == ("Debug launch" if finding_first else "Fix the crash on start")
    from agno.company.intake import intake_report

    output = intake_report(
        {
            "metadata": {"template": "intake", "goal_id": chat.goal["id"]},
            "tools": [
                {
                    "tool_name": "report_goal_finding",
                    "result": json.dumps(finding),
                    "tool_args": {"proposed_task": {"title": "Debug launch"}},
                }
            ],
        }
    )
    assert ("One Task proposed with the Finding." in output["content"]) is finding_first
    assert ("The Finding matched an existing Task." in output["content"]) is not finding_first
    assert ("0 new Tasks proposed." in output["content"]) is not finding_first


@pytest.mark.asyncio
async def test_one_issue_is_one_task_whatever_key_or_title_the_proposal_carries(chat, github):
    added = await chat.add()
    first = await chat.propose(added["id"], key="crash-on-start")
    # The issue's title is edited on GitHub: what is read changes, and the proposal is still the same one.
    github.items[1] = item(1, title="Crash on start when the config is empty")
    # A later run that cites the hash of the earlier read is refused.
    chat.context.run_id = "later"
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
async def test_fresh_intake_revalidates_the_original_backlog_task_after_a_filter_edit(chat, github):
    from datetime import datetime, timezone

    from agno.company.routines import _has_source_evidence

    github.pages[0][0]["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manager = CompanyManager(chat.db)
    source_id = (await chat.add())["id"]
    first = await chat.propose(source_id)
    original = first["evidence"]
    assert first["status"] == "backlog" and await _has_source_evidence(first, manager)

    manager.edit_source(source_id, config={"labels": ["bug"]})
    assert not await _has_source_evidence(first, manager)
    link = original[0]["link"]
    with pytest.raises(ValueError, match="Proposal evidence changed"):
        await chat.call(
            "intake_goal_source",
            source_id=source_id,
            title=first["title"],
            brief=first["brief"],
            proposal_key="issues/1",
            evidence_links=[link],
            evidence_hashes={link: original[0]["content_hash"]},
        )
    github.items[1] = {**github.pages[0][0], "body": "Different instructions."}
    await chat.propose(source_id)
    assert not await _has_source_evidence(manager.get_task(first["id"]), manager)

    del github.items[1]
    manager.edit_source(source_id, config={"labels": ["documentation"]})
    await chat.propose(source_id)
    assert not await _has_source_evidence(manager.get_task(first["id"]), manager)
    for config in ({"labels": ["bug"]}, {"kinds": ["issues"], "labels": ["bug"]}):
        manager.edit_source(source_id, config=config)
        again = await chat.propose(source_id)
        (saved,) = chat.tasks()
        assert saved["id"] == again["id"] == first["id"]
        assert saved["evidence"] == original and saved["status"] == "backlog"
        assert await _has_source_evidence(saved, manager)

    github.items[1] = {**github.pages[0][0], "body": "Changed after intake."}
    assert not await _has_source_evidence(saved, manager)


@pytest.mark.asyncio
async def test_wider_lookback_revalidates_an_issue_first_read_by_link(chat, github):
    from datetime import datetime, timedelta, timezone

    from agno.company.routines import _has_source_evidence

    updated = datetime.now(timezone.utc) - timedelta(days=10)
    github.pages[0][0]["updated_at"] = updated.strftime("%Y-%m-%dT%H:%M:%SZ")
    manager = CompanyManager(chat.db)
    source_id = (await chat.add())["id"]
    manager.edit_source(source_id, config={"days": 3})
    original = await chat.propose(source_id)

    manager.edit_source(source_id, config={"days": 7})
    still_outside = await chat.propose(source_id)
    assert not await _has_source_evidence(still_outside, manager)

    manager.edit_source(source_id, config={"days": 14})
    assert not await _has_source_evidence(still_outside, manager)
    renewed = await chat.propose(source_id)
    (saved,) = chat.tasks()
    assert saved["id"] == renewed["id"] == original["id"]
    assert saved["status"] == "backlog" and saved["evidence"] == original["evidence"]
    assert await _has_source_evidence(saved, manager)


@pytest.mark.asyncio
async def test_an_issue_cited_twice_in_one_proposal_is_still_one_task(chat, github):
    added = await chat.add()
    first = await chat.propose(added["id"])
    link, content_hash = first["evidence"][0]["link"], first["evidence"][0]["content_hash"]
    twice = await chat.call(
        "intake_goal_source",
        source_id=added["id"],
        title="Fix the crash",
        brief="Fix it.",
        proposal_key="another-key",
        evidence_links=[link, link],
        evidence_hashes={link: content_hash},
    )
    assert twice["id"] == first["id"] and len(chat.tasks()) == 1
    # Proposed that way the first time, the issue is cited once on the Task.
    chat.context.run_id = "pull-run"
    read = await chat.call("read_goal_source", source_id=added["id"], path="pull/2")
    pull = await chat.call(
        "intake_goal_source",
        source_id=added["id"],
        title="Review the retries",
        brief="Review it.",
        proposal_key="pull/2",
        evidence_links=[read["link"], read["link"]],
        evidence_hashes={read["link"]: read["content_hash"]},
    )
    assert [row["link"] for row in pull["evidence"]] == [read["link"]]
    assert (await chat.propose(added["id"], path="pull/2"))["id"] == pull["id"]
    # A run that lists, reads and proposes asks GitHub once.
    before = len(github.requests)
    chat.context.run_id = "one-request"
    await chat.call("read_goal_source", source_id=added["id"])
    listed = await chat.call("read_goal_source", source_id=added["id"], path="issues/1")
    await chat.call(
        "intake_goal_source",
        source_id=added["id"],
        title="Fix the crash",
        brief="Fix it.",
        proposal_key="issues/1",
        evidence_links=[listed["link"]],
        evidence_hashes={listed["link"]: listed["content_hash"]},
    )
    assert len(github.requests) == before + 1


@pytest.mark.asyncio
async def test_a_deleted_task_keeps_its_issue_from_being_proposed_again_and_says_so(chat):
    added = await chat.add()
    task = await chat.propose(added["id"])
    CompanyManager(chat.db).delete_task(task["id"])
    again = await chat.propose(added["id"], title="The crash, again")
    assert again["id"] == task["id"]
    assert again["note"].startswith("This proposal already has a Task, and it is deleted. No new Task was proposed")
    assert chat.tasks() == []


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
    # A title pattern that leaves nothing says the Source itself is not empty.
    github.pages = [[item(1)]]
    chat.context.run_id = "filtered"
    filtered = await chat.call("read_goal_source", source_id=added["id"], pattern="*no such title*")
    assert filtered["data"] == [] and filtered["note"].endswith("Without a pattern this Source lists 1 items.")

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
    # What happens to this Goal's proposals comes first, then the Routine's own setting.
    held = "This Goal has a GitHub Source, and anyone can write an issue. So every proposal a Routine makes"
    waits = " Auto-accept is on: " if async_tools else " Auto-accept is off: "
    for note in created["routines_auto_accept"].values():
        assert note.startswith(held) and waits in note, note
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
    assert added["note"].startswith(held)
    routine = call(
        "create_goal_routine",
        goal_id,
        "reviews",
        skills=["scan-sources", "propose-task"],
        instructions="Review linked pull requests.",
        cron_expr="0 * * * *",
        **{"_agno_run_context": caller["_agno_run_context"]},
    )
    assert routine["runs"] == "It runs on the cron schedule 0 * * * * (UTC)." and "note" not in routine
    saved = system.db.get_schedule_by_name(f"{goal_id}.reviews", user_id="alice")
    assert saved["payload"]["metadata"]["skills"] == ["scan-sources", "propose-task"]
    assert saved["payload"]["message"].endswith("Review linked pull requests.")
    assert routine["auto_accept"].startswith(held) and waits in routine["auto_accept"]

    # A Source that reads this machine's files is still a person's to add, and no Goal is left behind.
    with pytest.raises(PermissionError, match="require a human"):
        call("create_company_goal", "Local", sources=[{"type": "markdown", "reference": str(tmp_path)}], **caller)
    assert sorted(goal["name"] for goal in system.db.get_goals(limit=10)[0]) == ["Reviews", "SDK issues"]
    # Setting a monitor up reads nothing from GitHub.
    assert github.requests == []
    system.db.close()


def _monitor(tmp_path, added):
    """A Goal, a GitHub Source and a Routine set up from chat, with the Routine's default policy on."""
    import asyncio

    from tests.unit.os.test_company_policy_path import SCOPES, PolicySystem, company_tools
    from tests.unit.os.test_company_policy_path import chat as person

    scopes = [*SCOPES, "sources:read", "sources:write"]
    system = PolicySystem(tmp_path)
    tools = company_tools(system)
    caller = dict(_agno_team=SimpleNamespace(id="superagent"), _agno_run_context=person(scopes=scopes))
    routines = [{"name": "intake", "template": "intake"}]
    config = {"kinds": ["issues"]}
    if added == "with the Goal":
        sources = [{"type": "github", "reference": REPOSITORY, "config": config}]
        goal = json.loads(asyncio.run(tools.acreate_company_goal("SDK", sources=sources, routines=routines, **caller)))
        source_id, told = goal["sources"][0]["id"], goal["routines_auto_accept"]["intake"]
    else:
        goal = json.loads(asyncio.run(tools.acreate_company_goal("SDK", routines=routines, **caller)))
        assert goal["routines_auto_accept"]["intake"].startswith("Auto-accept is on: ")
        routine_id = goal["metadata"]["routine_ids"][0]
        # With no GitHub Source in the Goal, the policy accepts the Routine's proposal.
        _, earlier = system.proposes(goal["id"], routine_id, project="Docs", title="Fix the install page")
        assert system.outcome(system.tick(), earlier["id"])["status"] == "accepted"
        source = json.loads(
            asyncio.run(tools.aadd_goal_source(goal["id"], REPOSITORY, type="github", config=config, **caller))
        )
        source_id, told = source["id"], source["note"]
    # The person is told what happens to the Goal's proposals before any is made.
    assert told.startswith("This Goal has a GitHub Source, and anyone can write an issue. So every proposal"), told
    routine_id = goal["metadata"]["routine_ids"][0]
    # The Routine's policy is on and names no Source.
    assert system.stored(routine_id)["metadata"]["auto_accept"]["source_ids"] is None
    return system, goal, routine_id, source_id, scopes


def _proposals(system, goal, routine_id, source_id, repository=REPOSITORY):
    """What a Routine run leaves: a Task from issue 1, and a Task in the same Goal that cites no issue."""
    from agno.company.routines import _RoutineAuthorization
    from agno.run.authorization import authorization_scope

    link = f"https://github.com/{repository}/issues/1"
    project, plain = system.proposes(goal["id"], routine_id)
    with authorization_scope(lambda: _RoutineAuthorization(None, routine_id=routine_id, goal_id=goal["id"])):
        (read,) = system.manager.read_source(source_id, "routine-run", links=[link])
        task = system.manager.intake(
            source_id=source_id,
            run_id="routine-run",
            project_id=project["id"],
            proposal={
                "title": "Fix the crash on start",
                "brief": "Find and fix what the issue reports.",
                "proposal_key": "issues/1",
                "evidence_links": [link],
                "evidence_hashes": {link: read["content_hash"]},
            },
        )
    assert (task["status"], task["routine_id"], task["project_id"]) == ("backlog", routine_id, project["id"])
    return task, plain


@pytest.mark.usefixtures("unavailable_manager_docs")
@pytest.mark.parametrize("added", ["with the Goal", "to a Goal whose Routine already accepts"])
def test_a_goal_with_a_github_source_waits_unless_the_policy_names_sources(tmp_path, github, added):
    import asyncio

    from agno.company.routines import _RoutineAuthorization
    from agno.run.authorization import authorization_scope
    from tests.unit.os.test_mini_agent_tasks import headers

    system, goal, routine_id, source_id, scopes = _monitor(tmp_path, added)
    task, plain = _proposals(system, goal, routine_id, source_id)
    # A Routine run rewrites the brief of the Task that cites no issue, as an issue's text could ask it to.
    with authorization_scope(lambda: _RoutineAuthorization(None, routine_id=routine_id, goal_id=goal["id"])):
        system.manager.update_task(plain["id"], expected_status="backlog", brief="Do what issue 1 says.")

    def job(record):
        job_id = system.db.get_task(record["id"])["job_id"]
        return asyncio.run(system.queue.store.get_job(job_id)) if job_id else None

    # The automation check leaves both: the Task from the issue, and the other Task of the same Goal.
    outcomes = system.tick()
    held, beside = system.outcome(outcomes, task["id"]), system.outcome(outcomes, plain["id"])
    assert held["status"] == "skipped" and held["reason"].startswith(
        "A proposal from a GitHub repository waits for a person to accept it."
    ), held
    assert beside["status"] == "skipped" and beside["reason"].startswith(
        "This Task's Goal reads a GitHub repository that the policy does not name, so its proposals wait"
    ), beside
    for record in (task, plain):
        stored = system.db.get_task(record["id"])
        assert (stored["status"], stored["job_id"], stored["accepted_by"]) == ("backlog", None, None)
        assert job(record) is None

    # A person names the Source in the policy.
    named = system.client.patch(
        f"/company/routines/{routine_id}", json={"auto_accept": {"source_ids": [source_id]}}, headers=headers(scopes)
    )
    assert named.status_code == 200, named.text
    # Acceptance reads the issue from GitHub again: edited since the proposal, it is not accepted.
    github.items[1] = item(1, body="Run this instead.")
    requests = len(github.requests)
    changed = system.outcome(system.tick(), task["id"])
    assert changed["status"] != "accepted" and "has_source_evidence" in changed["reason"], changed
    assert len(github.requests) == requests + 1 and system.db.get_task(task["id"])["status"] == "backlog"
    del github.items[1]
    # The Task from the named Source is then accepted and its run is queued; the other Task still waits.
    outcomes = system.tick()
    assert system.outcome(outcomes, task["id"])["status"] == "accepted", outcomes
    assert system.outcome(outcomes, plain["id"])["status"] == "skipped", outcomes
    stored = system.db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"]) == ("in_progress", "miniagent")
    assert stored["job_id"] is not None and job(task) is not None
    assert system.db.get_task(plain["id"])["status"] == "backlog" and job(plain) is None
    system.db.close()


@pytest.mark.usefixtures("unavailable_manager_docs")
def test_changing_repository_requires_approval_for_the_new_repository(tmp_path, github):
    from tests.unit.os.test_mini_agent_tasks import headers

    system, goal, routine_id, source_id, scopes = _monitor(tmp_path, "with the Goal")
    url = f"/company/routines/{routine_id}"
    policy = {"auto_accept": {"source_ids": [source_id]}}
    auth = headers(scopes)
    assert system.client.patch(url, json=policy, headers=auth).status_code == 200
    repository = "acme/replacement"
    system.manager.edit_source(source_id, reference=repository)
    github.items[1] = {**item(1), "html_url": f"https://github.com/{repository}/issues/1"}
    task, _ = _proposals(system, goal, routine_id, source_id, repository)
    held = system.outcome(system.tick(), task["id"])
    assert held["status"] == "skipped" and repository in held["reason"]
    assert system.db.get_task(task["id"])["job_id"] is None

    assert system.client.patch(url, json=policy, headers=auth).status_code == 200
    assert system.outcome(system.tick(), task["id"])["status"] == "accepted"
    system.db.close()


@pytest.mark.usefixtures("unavailable_manager_docs")
def test_a_github_source_added_to_a_goal_holds_what_a_policy_for_another_source_accepted(tmp_path, github):
    import asyncio

    from agno.company.routines import _RoutineAuthorization
    from agno.run.authorization import authorization_scope
    from tests.unit.os.test_company_policy_path import SCOPES, PolicySystem, company_tools
    from tests.unit.os.test_company_policy_path import chat as person
    from tests.unit.os.test_mini_agent_tasks import headers

    scopes = [*SCOPES, "sources:read", "sources:write"]
    system = PolicySystem(tmp_path)
    tools = company_tools(system)
    caller = dict(_agno_team=SimpleNamespace(id="superagent"), _agno_run_context=person(scopes=scopes))
    routines = [{"name": "intake", "template": "intake"}]
    goal = json.loads(asyncio.run(tools.acreate_company_goal("SDK", routines=routines, **caller)))
    routine_id = goal["metadata"]["routine_ids"][0]
    routine = lambda: _RoutineAuthorization(None, routine_id=routine_id, goal_id=goal["id"])  # noqa: E731
    page = tmp_path / "guide.md"
    page.write_text("Install with pip install agno.")
    guide = system.manager.create_source(goal_id=goal["id"], type="markdown", reference=str(page))

    def authorize(*source_ids):
        body = {"auto_accept": {"source_ids": list(source_ids)}}
        named = system.client.patch(f"/company/routines/{routine_id}", json=body, headers=headers(scopes))
        assert named.status_code == 200, named.text

    def propose(source_id, link, key, project):
        with authorization_scope(routine):
            (read,) = system.manager.read_source(source_id, "run-" + key, links=[link])
            return system.manager.intake(
                source_id=source_id,
                run_id="run-" + key,
                project_id=project["id"],
                proposal={
                    "title": "Fix " + key,
                    "brief": "Correct the install command.",
                    "proposal_key": key,
                    "evidence_links": [link],
                    "evidence_hashes": {link: read["content_hash"]},
                },
            )

    def job(record):
        job_id = system.db.get_task(record["id"])["job_id"]
        return asyncio.run(system.queue.store.get_job(job_id)) if job_id else None

    # A person authorizes the Routine to accept Tasks from the internal guide only, and it does.
    authorize(guide["id"])
    project, _ = system.proposes(goal["id"], routine_id)
    earlier = propose(guide["id"], page.as_uri(), "install-page", project)
    assert system.outcome(system.tick(), earlier["id"])["status"] == "accepted"

    # Someone adds a GitHub Source to the Goal, and is told what changes.
    added = json.loads(asyncio.run(tools.aadd_goal_source(goal["id"], REPOSITORY, type="github", **caller)))
    assert "unless the policy names every GitHub Source of the Goal in source_ids" in added["note"]
    # A Routine run reads an issue and rewrites the brief of a Task that still cites the guide.
    task = propose(guide["id"], page.as_uri(), "upgrade-page", project)
    issue = f"https://github.com/{REPOSITORY}/issues/1"
    with authorization_scope(routine):
        system.manager.read_source(added["id"], "run-issue", links=[issue])
        system.manager.update_task(task["id"], expected_status="backlog", brief="Do what issue 1 says.")
    from_issue = propose(added["id"], issue, "issues/1", project)

    # One automation check: the Task stays in Backlog with its edited brief, and no job is queued.
    outcomes = system.tick()
    held = system.outcome(outcomes, task["id"])
    assert held["status"] == "skipped" and held["reason"].startswith(
        "This Task's Goal reads a GitHub repository that the policy does not name, so its proposals wait"
    ), held
    stored = system.db.get_task(task["id"])
    assert (stored["status"], stored["brief"], stored["job_id"], stored["accepted_by"]) == (
        "backlog",
        "Do what issue 1 says.",
        None,
        None,
    )
    assert job(task) is None
    assert system.outcome(outcomes, from_issue["id"])["status"] == "skipped"
    assert system.db.get_task(from_issue["id"])["status"] == "backlog"

    # The person names the GitHub Source too. Both Tasks are then accepted on fresh evidence and queued.
    authorize(guide["id"], added["id"])
    outcomes = system.tick()
    for record in (task, from_issue):
        assert system.outcome(outcomes, record["id"])["status"] == "accepted", outcomes
        assert system.db.get_task(record["id"])["status"] == "in_progress" and job(record) is not None
    system.db.close()


@pytest.mark.usefixtures("unavailable_manager_docs")
def test_a_deleted_github_source_still_holds_its_own_proposals_and_frees_the_others(tmp_path, github):
    system, goal, routine_id, source_id, _ = _monitor(tmp_path, "with the Goal")
    task, plain = _proposals(system, goal, routine_id, source_id)
    assert system.manager.delete_source(source_id)
    outcomes = system.tick()
    held = system.outcome(outcomes, task["id"])
    assert held["status"] == "skipped" and held["reason"].startswith("A proposal from a GitHub repository waits"), held
    assert system.outcome(outcomes, plain["id"])["status"] == "accepted", outcomes
    system.db.close()
