"""Source filter and opt-in pagination on the GET /agents, /teams and /workflows list endpoints.

Without page/limit the endpoints keep returning a bare array, so existing clients
are unaffected. With either one they return a PaginatedResponse ({data, meta})
that pages over code-defined components followed by DB-loaded ones. ``source``
narrows the list to one of the two before paging, so total_count matches the tab.
"""

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from agno.workflow import Workflow

ROUTES = ["/agents", "/teams", "/workflows"]


def build_client(tmp_path, monkeypatch, authorization=False, db_calls=None):
    db = SqliteDb(db_file=str(tmp_path / "t.db"))
    # Two code-defined and three DB-loaded components per type, so pages can
    # straddle the boundary between the two sources.
    agents = [Agent(id=f"code-agent-{i}", name=f"Code Agent {i}", db=db) for i in (1, 2)]
    teams = [Team(id=f"code-team-{i}", name=f"Code Team {i}", members=[], db=db) for i in (1, 2)]
    workflows = [Workflow(id=f"code-wf-{i}", name=f"Code WF {i}", db=db, steps=[]) for i in (1, 2)]
    app = AgentOS(agents=agents, teams=teams, workflows=workflows, db=db, telemetry=False).get_app()

    def stored(route, build):
        def loader(db, registry=None, exclude_component_ids=None, user_id=None):
            if db_calls is not None:
                db_calls.append(route)
            return [build(i) for i in (1, 2, 3)]

        return loader

    monkeypatch.setattr(
        "agno.agent.agent.get_agents",
        stored("/agents", lambda i: Agent(id=f"db-agent-{i}", name=f"DB Agent {i}")),
    )
    monkeypatch.setattr(
        "agno.team.team.get_teams",
        stored("/teams", lambda i: Team(id=f"db-team-{i}", name=f"DB Team {i}", members=[])),
    )
    monkeypatch.setattr(
        "agno.workflow.workflow.get_workflows",
        stored("/workflows", lambda i: Workflow(id=f"db-wf-{i}", name=f"DB WF {i}", steps=[])),
    )

    if authorization:

        @app.middleware("http")
        async def _enable_authz(request, call_next):
            request.state.authorization_enabled = True
            return await call_next(request)

        # The caller cannot see the last DB-loaded component of each type
        async def scoped_filter(request, resources, resource_type):
            return [r for r in resources if not str(getattr(r, "id", "")).endswith("-3")]

        async def scoped_ids(request, kind):
            return {"scoped"}

        monkeypatch.setattr("agno.os.auth.afilter_resources_by_access", scoped_filter)
        monkeypatch.setattr("agno.os.auth.aget_accessible_resources", scoped_ids)

    return TestClient(app, raise_server_exceptions=False)


def ids_of(items):
    return [item.get("id") or item.get("workflow_id") for item in items]


def prefix(route):
    return {"/agents": "agent", "/teams": "team", "/workflows": "wf"}[route]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    return build_client(tmp_path, monkeypatch)


@pytest.mark.parametrize("route", ROUTES)
class TestOptInPagination:
    def test_without_params_returns_the_full_bare_list(self, client, route):
        response = client.get(route)

        assert response.status_code == 200, response.text[:300]
        body = response.json()
        assert isinstance(body, list)
        p = prefix(route)
        assert ids_of(body) == [f"code-{p}-1", f"code-{p}-2", f"db-{p}-1", f"db-{p}-2", f"db-{p}-3"]
        assert [item["is_component"] for item in body] == [False, False, True, True, True]

    def test_page_spans_code_and_db_components(self, client, route):
        response = client.get(route, params={"page": 2, "limit": 2})

        assert response.status_code == 200, response.text[:300]
        body = response.json()
        p = prefix(route)
        assert ids_of(body["data"]) == [f"db-{p}-1", f"db-{p}-2"]
        assert body["meta"]["page"] == 2
        assert body["meta"]["limit"] == 2
        assert body["meta"]["total_count"] == 5
        assert body["meta"]["total_pages"] == 3

    def test_limit_alone_starts_at_page_one(self, client, route):
        body = client.get(route, params={"limit": 3}).json()

        p = prefix(route)
        assert ids_of(body["data"]) == [f"code-{p}-1", f"code-{p}-2", f"db-{p}-1"]
        assert body["meta"]["page"] == 1

    def test_page_alone_uses_default_limit(self, client, route):
        body = client.get(route, params={"page": 1}).json()

        assert len(body["data"]) == 5
        assert body["meta"]["limit"] == 20
        assert body["meta"]["total_pages"] == 1

    def test_page_past_the_end_is_empty(self, client, route):
        body = client.get(route, params={"page": 4, "limit": 2}).json()

        assert body["data"] == []
        assert body["meta"]["total_count"] == 5

    def test_rejects_page_zero(self, client, route):
        assert client.get(route, params={"page": 0}).status_code == 422

    def test_rejects_limit_above_the_cap(self, client, route):
        assert client.get(route, params={"limit": 101}).status_code == 422
        assert client.get(route, params={"limit": 100}).status_code == 200


@pytest.mark.parametrize("route", ROUTES)
class TestSourceFilter:
    def test_code_lists_only_code_components_and_skips_the_db(self, tmp_path, monkeypatch, route):
        db_calls = []
        client = build_client(tmp_path, monkeypatch, db_calls=db_calls)

        body = client.get(route, params={"source": "code"}).json()

        p = prefix(route)
        assert ids_of(body) == [f"code-{p}-1", f"code-{p}-2"]
        assert db_calls == []

    def test_studio_lists_only_stored_components(self, client, route):
        body = client.get(route, params={"source": "studio"}).json()

        p = prefix(route)
        assert ids_of(body) == [f"db-{p}-1", f"db-{p}-2", f"db-{p}-3"]
        assert all(item["is_component"] for item in body)

    def test_all_is_the_default(self, client, route):
        assert client.get(route, params={"source": "all"}).json() == client.get(route).json()

    def test_source_applies_before_paging(self, client, route):
        body = client.get(route, params={"source": "studio", "page": 2, "limit": 2}).json()

        p = prefix(route)
        assert ids_of(body["data"]) == [f"db-{p}-3"]
        assert body["meta"]["total_count"] == 3
        assert body["meta"]["total_pages"] == 2

    def test_rejects_an_unknown_source(self, client, route):
        assert client.get(route, params={"source": "builder"}).status_code == 422


@pytest.mark.parametrize("route", ROUTES)
def test_total_count_excludes_components_the_caller_cannot_see(tmp_path, monkeypatch, route):
    client = build_client(tmp_path, monkeypatch, authorization=True)

    body = client.get(route, params={"page": 1, "limit": 10}).json()

    p = prefix(route)
    assert f"db-{p}-3" not in ids_of(body["data"])
    assert body["meta"]["total_count"] == 4


def test_stored_workflow_that_cannot_be_listed_is_not_counted(client, monkeypatch):
    from agno.os.schema import WorkflowSummaryResponse

    build = WorkflowSummaryResponse.from_workflow.__func__

    def from_workflow(cls, workflow, is_component=False):
        if workflow.id == "db-wf-1":
            raise ValueError("stored config cannot be summarised")
        return build(cls, workflow, is_component)

    monkeypatch.setattr(WorkflowSummaryResponse, "from_workflow", classmethod(from_workflow))

    body = client.get("/workflows", params={"source": "studio", "page": 1, "limit": 2}).json()

    assert ids_of(body["data"]) == ["db-wf-2", "db-wf-3"]
    assert body["meta"]["total_count"] == 2
    assert body["meta"]["total_pages"] == 1
