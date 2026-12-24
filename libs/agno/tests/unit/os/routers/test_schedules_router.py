"""Tests for the schedule REST API router.

The ``client`` fixture mounts the router on a bare ``FastAPI()``, so these tests
exercise FastAPI's default exception handlers, not agno's. The owned-app contract
(AgentOS's own handlers) is pinned in ``tests/unit/os/test_validation_error_body.py``.
"""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.eval import Case, EvalSuite
from agno.os.routers.schedules import get_schedule_router
from agno.os.settings import AgnoAPISettings

# =============================================================================
# Fixtures
# =============================================================================


def _make_schedule_dict(**overrides):
    """Create a schedule dict with sensible defaults."""
    now = int(time.time())
    d = {
        "id": "sched-1",
        "name": "daily-check",
        "description": None,
        "method": "POST",
        "endpoint": "/agents/my-agent/runs",
        "payload": None,
        "cron_expr": "0 9 * * *",
        "timezone": "UTC",
        "timeout_seconds": 3600,
        "max_retries": 0,
        "retry_delay_seconds": 60,
        "enabled": True,
        "next_run_at": now + 3600,
        "locked_by": None,
        "locked_at": None,
        "created_at": now,
        "updated_at": None,
    }
    d.update(overrides)
    return d


@pytest.fixture
def mock_db():
    """Create a mock DB with schedule methods."""
    db = MagicMock()
    db.get_schedules = MagicMock(return_value=[])
    db.get_schedule = MagicMock(return_value=None)
    db.get_schedule_by_name = MagicMock(return_value=None)
    db.create_schedule = MagicMock(return_value=_make_schedule_dict())
    db.update_schedule = MagicMock(return_value=_make_schedule_dict())
    db.delete_schedule = MagicMock(return_value=True)
    db.get_schedule_runs = MagicMock(return_value=[])
    db.get_schedule_run = MagicMock(return_value=None)
    return db


@pytest.fixture
def settings():
    """Create test settings with auth disabled (no security key = auth disabled)."""
    return AgnoAPISettings()


@pytest.fixture
def client(mock_db, settings):
    app = FastAPI()
    router = get_schedule_router(os_db=mock_db, settings=settings)
    app.include_router(router)
    return TestClient(app)


@pytest.fixture
def scoped_client(mock_db, settings):
    """Build a client whose requests carry a scope set, as the auth layer would."""

    def _make(scopes, authorization_enabled=True):
        app = FastAPI()

        @app.middleware("http")
        async def _attach_scopes(request, call_next):
            request.state.scopes = list(scopes)
            request.state.authorization_enabled = authorization_enabled
            return await call_next(request)

        app.include_router(get_schedule_router(os_db=mock_db, settings=settings))
        return TestClient(app)

    return _make


# =============================================================================
# Tests: GET /schedules
# =============================================================================


class TestListSchedules:
    def test_empty_list(self, client, mock_db):
        mock_db.get_schedules = MagicMock(return_value=([], 0))
        resp = client.get("/schedules")
        assert resp.status_code == 200
        assert resp.json()["data"] == []

    def test_returns_schedules(self, client, mock_db):
        schedules = [_make_schedule_dict(id="s1"), _make_schedule_dict(id="s2", name="second")]
        mock_db.get_schedules = MagicMock(return_value=(schedules, 2))
        resp = client.get("/schedules")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert len(data) == 2
        assert data[0]["id"] == "s1"

    def test_filter_enabled(self, client, mock_db):
        mock_db.get_schedules = MagicMock(return_value=([], 0))
        client.get("/schedules?enabled=true")
        mock_db.get_schedules.assert_called_once()
        call_kwargs = mock_db.get_schedules.call_args[1]
        assert call_kwargs["enabled"] is True


# =============================================================================
# Tests: POST /schedules
# =============================================================================


class TestCreateSchedule:
    @patch("agno.scheduler.cron._require_pytz")
    @patch("agno.scheduler.cron._require_croniter")
    @patch("agno.scheduler.cron.validate_cron_expr", return_value=True)
    @patch("agno.scheduler.cron.validate_timezone", return_value=True)
    @patch("agno.scheduler.cron.compute_next_run", return_value=int(time.time()) + 60)
    def test_create_success(self, mock_compute, mock_tz, mock_cron, mock_req_cron, mock_req_pytz, client, mock_db):
        mock_db.get_schedule_by_name = MagicMock(return_value=None)
        created = _make_schedule_dict(name="new-sched")
        mock_db.create_schedule = MagicMock(return_value=created)

        resp = client.post(
            "/schedules",
            json={
                "name": "new-sched",
                "cron_expr": "0 9 * * *",
                "endpoint": "/agents/a1/runs",
            },
        )
        assert resp.status_code == 201
        assert resp.json()["name"] == "new-sched"
        mock_db.create_schedule.assert_called_once()

    @patch("agno.scheduler.cron._require_pytz")
    @patch("agno.scheduler.cron._require_croniter")
    @patch("agno.scheduler.cron.validate_cron_expr", return_value=False)
    def test_create_invalid_cron(self, mock_cron, mock_req_cron, mock_req_pytz, client, mock_db):
        resp = client.post(
            "/schedules",
            json={
                "name": "bad-cron",
                "cron_expr": "not valid",
                "endpoint": "/test",
            },
        )
        assert resp.status_code == 422

    @patch("agno.scheduler.cron._require_pytz")
    @patch("agno.scheduler.cron._require_croniter")
    @patch("agno.scheduler.cron.validate_cron_expr", return_value=True)
    @patch("agno.scheduler.cron.validate_timezone", return_value=True)
    @patch("agno.scheduler.cron.compute_next_run", return_value=int(time.time()) + 60)
    def test_create_duplicate_name(
        self, mock_compute, mock_tz, mock_cron, mock_req_cron, mock_req_pytz, client, mock_db
    ):
        mock_db.get_schedule_by_name = MagicMock(return_value=_make_schedule_dict())
        resp = client.post(
            "/schedules",
            json={
                "name": "daily-check",
                "cron_expr": "0 9 * * *",
                "endpoint": "/agents/a1/runs",
            },
        )
        assert resp.status_code == 409
        assert "already exists" in resp.json()["detail"]


# =============================================================================
# Tests: GET /schedules/{schedule_id}
# =============================================================================


class TestGetSchedule:
    def test_found(self, client, mock_db):
        sched = _make_schedule_dict()
        mock_db.get_schedule = MagicMock(return_value=sched)
        resp = client.get("/schedules/sched-1")
        assert resp.status_code == 200
        assert resp.json()["id"] == "sched-1"

    def test_not_found(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=None)
        resp = client.get("/schedules/missing")
        assert resp.status_code == 404


# =============================================================================
# Tests: PATCH /schedules/{schedule_id}
# =============================================================================


class TestUpdateSchedule:
    def test_update_description(self, client, mock_db):
        existing = _make_schedule_dict()
        updated = _make_schedule_dict(description="Updated desc")
        mock_db.get_schedule = MagicMock(return_value=existing)
        mock_db.update_schedule = MagicMock(return_value=updated)

        resp = client.patch("/schedules/sched-1", json={"description": "Updated desc"})
        assert resp.status_code == 200
        mock_db.update_schedule.assert_called_once()

    def test_update_not_found(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=None)
        resp = client.patch("/schedules/missing", json={"description": "x"})
        assert resp.status_code == 404

    def test_update_empty_body(self, client, mock_db):
        existing = _make_schedule_dict()
        mock_db.get_schedule = MagicMock(return_value=existing)
        resp = client.patch("/schedules/sched-1", json={})
        assert resp.status_code == 200
        mock_db.update_schedule.assert_not_called()

    def test_update_invalid_endpoint_full_url(self, client, mock_db):
        # ScheduleUpdate has its own copy of the full-URL branch; cover it like the
        # create-side one. The value starts with "/" and contains "://".
        resp = client.patch("/schedules/sched-1", json={"endpoint": "/proxy?u=http://example.com"})
        assert resp.status_code == 422
        assert "Endpoint must be a path, not a full URL" in resp.text


# =============================================================================
# Tests: DELETE /schedules/{schedule_id}
# =============================================================================


class TestDeleteSchedule:
    def test_delete_success(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=_make_schedule_dict())
        mock_db.delete_schedule = MagicMock(return_value=True)
        resp = client.delete("/schedules/sched-1")
        assert resp.status_code == 204
        # user_isolation is off here, so the router scopes the delete with ``user_id=None``.
        mock_db.delete_schedule.assert_called_once_with("sched-1", user_id=None)

    def test_delete_not_found(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=None)
        resp = client.delete("/schedules/missing")
        assert resp.status_code == 404


# =============================================================================
# Tests: POST /schedules/{schedule_id}/enable
# =============================================================================


class TestEnableSchedule:
    @patch("agno.scheduler.cron._require_pytz")
    @patch("agno.scheduler.cron._require_croniter")
    @patch("agno.scheduler.cron.compute_next_run", return_value=int(time.time()) + 60)
    def test_enable_success(self, mock_compute, mock_req_cron, mock_req_pytz, client, mock_db):
        existing = _make_schedule_dict(enabled=False)
        enabled = _make_schedule_dict(enabled=True)
        mock_db.get_schedule = MagicMock(return_value=existing)
        mock_db.update_schedule = MagicMock(return_value=enabled)

        resp = client.post("/schedules/sched-1/enable")
        assert resp.status_code == 200
        assert resp.json()["enabled"] is True

    def test_enable_not_found(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=None)
        resp = client.post("/schedules/missing/enable")
        assert resp.status_code == 404


# =============================================================================
# Tests: POST /schedules/{schedule_id}/disable
# =============================================================================


class TestDisableSchedule:
    def test_disable_success(self, client, mock_db):
        existing = _make_schedule_dict(enabled=True)
        disabled = _make_schedule_dict(enabled=False)
        mock_db.get_schedule = MagicMock(return_value=existing)
        mock_db.update_schedule = MagicMock(return_value=disabled)

        resp = client.post("/schedules/sched-1/disable")
        assert resp.status_code == 200
        assert resp.json()["enabled"] is False

    def test_disable_not_found(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=None)
        resp = client.post("/schedules/missing/disable")
        assert resp.status_code == 404


# =============================================================================
# Tests: POST /schedules/{schedule_id}/trigger
# =============================================================================


class TestTriggerSchedule:
    def test_trigger_no_executor(self, client, mock_db):
        """Without a scheduler_executor on app.state, trigger returns 503."""
        mock_db.get_schedule = MagicMock(return_value=_make_schedule_dict())
        resp = client.post("/schedules/sched-1/trigger")
        assert resp.status_code == 503

    def test_trigger_disabled_schedule(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=_make_schedule_dict(enabled=False))
        resp = client.post("/schedules/sched-1/trigger")
        assert resp.status_code == 409
        assert "disabled" in resp.json()["detail"].lower()


# =============================================================================
# Tests: GET /schedules/{schedule_id}/runs
# =============================================================================


class TestListScheduleRuns:
    def test_history_pages_show_distinct_runs_newest_first(self, tmp_path, settings):
        from contextlib import closing

        from agno.db.schemas.scheduler import ScheduleRun
        from agno.db.sqlite import SqliteDb

        with closing(SqliteDb(db_file=str(tmp_path / "history.db"))) as db:
            db.create_schedule(_make_schedule_dict())
            for timestamp in (101, 102):
                run = ScheduleRun(
                    id=f"run-{timestamp}", schedule_id="sched-1", triggered_at=timestamp, created_at=timestamp
                )
                db.create_schedule_run(run.to_dict())

            app = FastAPI()
            app.include_router(get_schedule_router(os_db=db, settings=settings))
            with TestClient(app) as client:
                for page, expected in [(1, "run-102"), (2, "run-101")]:
                    response = client.get("/schedules/sched-1/runs", params={"limit": 1, "page": page})
                    assert response.status_code == 200
                    body = response.json()
                    assert [row["id"] for row in body["data"]] == [expected]
                    assert body["meta"]["page"] == page
                    assert body["meta"]["total_count"] == 2
                    assert body["meta"]["total_pages"] == 2

    def test_list_runs(self, client, mock_db):
        now = int(time.time())
        runs = [
            {
                "id": "r1",
                "schedule_id": "sched-1",
                "attempt": 1,
                "triggered_at": now,
                "completed_at": now + 10,
                "status": "success",
                "status_code": 200,
                "run_id": None,
                "session_id": None,
                "error": None,
                "created_at": now,
            }
        ]
        mock_db.get_schedule = MagicMock(return_value=_make_schedule_dict())
        mock_db.get_schedule_runs = MagicMock(return_value=(runs, 1))
        resp = client.get("/schedules/sched-1/runs")
        assert resp.status_code == 200
        assert len(resp.json()["data"]) == 1

    def test_list_runs_schedule_not_found(self, client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=None)
        resp = client.get("/schedules/missing/runs")
        assert resp.status_code == 404


# =============================================================================
# Tests: GET /schedules/{schedule_id}/runs/{run_id}
# =============================================================================


class TestGetScheduleRun:
    def test_get_run_found(self, client, mock_db):
        now = int(time.time())
        run = {
            "id": "r1",
            "schedule_id": "sched-1",
            "attempt": 1,
            "triggered_at": now,
            "completed_at": now + 10,
            "status": "success",
            "status_code": 200,
            "run_id": None,
            "session_id": None,
            "error": None,
            "created_at": now,
        }
        mock_db.get_schedule_run = MagicMock(return_value=run)
        resp = client.get("/schedules/sched-1/runs/r1")
        assert resp.status_code == 200
        assert resp.json()["id"] == "r1"

    def test_get_run_not_found(self, client, mock_db):
        mock_db.get_schedule_run = MagicMock(return_value=None)
        resp = client.get("/schedules/sched-1/runs/missing")
        assert resp.status_code == 404

    def test_get_run_wrong_schedule(self, client, mock_db):
        run = {
            "id": "r1",
            "schedule_id": "other-sched",
            "attempt": 1,
            "status": "success",
            "created_at": int(time.time()),
        }
        mock_db.get_schedule_run = MagicMock(return_value=run)
        resp = client.get("/schedules/sched-1/runs/r1")
        assert resp.status_code == 404


# =============================================================================
# Tests: Pydantic schema validation
# =============================================================================


class TestScheduleCreateValidation:
    def test_invalid_name(self, client, mock_db):
        resp = client.post(
            "/schedules",
            json={
                "name": "!invalid name!",
                "cron_expr": "0 9 * * *",
                "endpoint": "/agents/a1/runs",
            },
        )
        assert resp.status_code == 422

    def test_invalid_endpoint_no_slash(self, client, mock_db):
        resp = client.post(
            "/schedules",
            json={
                "name": "test",
                "cron_expr": "0 9 * * *",
                "endpoint": "no-leading-slash",
            },
        )
        assert resp.status_code == 422

    def test_invalid_endpoint_full_url(self, client, mock_db):
        # Starts with "/" and contains "://" so it reaches the full-URL branch;
        # a bare "http://..." trips the leading-slash check first.
        resp = client.post(
            "/schedules",
            json={
                "name": "test",
                "cron_expr": "0 9 * * *",
                "endpoint": "/proxy?u=http://example.com",
            },
        )
        assert resp.status_code == 422
        assert "Endpoint must be a path, not a full URL" in resp.text

    def test_invalid_method(self, client, mock_db):
        resp = client.post(
            "/schedules",
            json={
                "name": "test",
                "cron_expr": "0 9 * * *",
                "endpoint": "/agents/a1/runs",
                "method": "INVALID",
            },
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "endpoint",
        ["/agents/a1/runs", "/teams/t1/runs", "/workflows/w1/runs", "/agents/a1/runs/"],
    )
    def test_run_endpoints_accepted(self, client, mock_db, endpoint):
        resp = client.post(
            "/schedules",
            json={
                "name": "test",
                "cron_expr": "0 9 * * *",
                "endpoint": endpoint,
            },
        )
        assert resp.status_code == 201


class TestScheduleNameUniqueness:
    """A schedule name is unique per owner, not globally."""

    def _body(self):
        return {"name": "nightly", "cron_expr": "0 9 * * *", "endpoint": "/agents/a1/runs"}

    def test_two_owners_may_share_a_name(self, client, mock_db):
        owned = {"alice": _make_schedule_dict(name="nightly")}
        mock_db.get_schedule_by_name = MagicMock(side_effect=lambda name, user_id=None: owned.get(user_id))

        with patch("agno.os.routers.schedules.router.get_scoped_user_id", return_value="bob"):
            resp = client.post("/schedules", json=self._body())

        assert resp.status_code == 201

    def test_same_owner_reusing_a_name_is_a_conflict(self, client, mock_db):
        owned = {"alice": _make_schedule_dict(name="nightly")}
        mock_db.get_schedule_by_name = MagicMock(side_effect=lambda name, user_id=None: owned.get(user_id))

        with patch("agno.os.routers.schedules.router.get_scoped_user_id", return_value="alice"):
            resp = client.post("/schedules", json=self._body())

        assert resp.status_code == 409


class TestScheduleRunScope:
    """The executor fires a schedule with the internal service token, so the creator must hold its scope."""

    def _body(self, endpoint="/agents/a1/runs"):
        return {"name": "test", "cron_expr": "0 9 * * *", "endpoint": endpoint}

    def test_missing_run_scope_is_forbidden(self, scoped_client, mock_db):
        resp = scoped_client(["schedules:write"]).post("/schedules", json=self._body())
        assert resp.status_code == 403

    def test_non_run_endpoint_is_admin_only(self, scoped_client, mock_db):
        body = self._body("/schedules/someone-elses")
        assert scoped_client(["schedules:write"]).post("/schedules", json=body).status_code == 403
        assert scoped_client(["agent_os:admin"]).post("/schedules", json=body).status_code == 201

    def test_run_scope_allows_create(self, scoped_client, mock_db):
        resp = scoped_client(["schedules:write", "agents:run"]).post("/schedules", json=self._body())
        assert resp.status_code == 201

    def test_per_resource_run_scope_allows_create(self, scoped_client, mock_db):
        resp = scoped_client(["schedules:write", "agents:a1:run"]).post("/schedules", json=self._body())
        assert resp.status_code == 201

    def test_run_scope_for_another_component_is_forbidden(self, scoped_client, mock_db):
        resp = scoped_client(["schedules:write", "agents:run"]).post("/schedules", json=self._body("/teams/t1/runs"))
        assert resp.status_code == 403

    def test_authorization_disabled_skips_the_check(self, scoped_client, mock_db):
        """With RBAC off, scopes are unenforced everywhere else -- don't enforce here."""
        client = scoped_client([], authorization_enabled=False)
        assert client.post("/schedules", json=self._body()).status_code == 201
        assert client.post("/schedules", json=self._body("/health")).status_code == 201

    def test_non_post_method_on_a_run_path_is_admin_only(self, scoped_client, mock_db):
        """Only POST reaches a run endpoint, so any other method is an arbitrary call."""
        body = {**self._body(), "method": "DELETE"}
        assert scoped_client(["schedules:write", "agents:run"]).post("/schedules", json=body).status_code == 403
        assert scoped_client(["agent_os:admin"]).post("/schedules", json=body).status_code == 201

    def test_reserved_principal_may_not_own_a_schedule(self, mock_db, settings):
        """The internal service token authenticates as a reserved principal."""
        app = FastAPI()

        @app.middleware("http")
        async def _attach_reserved_principal(request, call_next):
            request.state.user_id = "__scheduler__"
            return await call_next(request)

        app.include_router(get_schedule_router(os_db=mock_db, settings=settings))
        resp = TestClient(app).post("/schedules", json=self._body())

        assert resp.status_code == 403
        mock_db.create_schedule.assert_not_called()

    def test_admin_may_create(self, scoped_client, mock_db):
        resp = scoped_client(["agent_os:admin"]).post("/schedules", json=self._body())
        assert resp.status_code == 201

    def test_eval_suite_run_needs_run_on_its_agent_and_evals_write(self, scoped_client, mock_db):
        """Scheduling a suite asks what running it by hand asks: run on its one agent, plus evals:write."""
        suite = EvalSuite(id="s1", cases=(Case(name="c", agent=Agent(id="a1"), input="q", criteria="k"),))

        def _client(scopes):
            client = scoped_client(scopes)
            client.app.state.eval_suites = [suite]
            return client

        body = self._body("/eval-suites/s1/runs")
        assert (
            _client(["schedules:write", "evals:write", "agents:a1:run"]).post("/schedules", json=body).status_code
            == 201
        )
        assert _client(["schedules:write", "agents:a1:run"]).post("/schedules", json=body).status_code == 403
        assert (
            _client(["schedules:write", "evals:write", "agents:a2:run"]).post("/schedules", json=body).status_code
            == 403
        )
        unknown = self._body("/eval-suites/nope/runs")
        assert (
            _client(["schedules:write", "evals:write", "agents:run"]).post("/schedules", json=unknown).status_code
            == 404
        )
        # Without evals:write an unknown and a real suite answer alike, as /agents/<id>/runs does.
        assert _client(["schedules:write"]).post("/schedules", json=unknown).status_code == 403
        assert _client(["schedules:write"]).post("/schedules", json=body).status_code == 403

    def test_repointing_endpoint_rechecks_scope(self, scoped_client, mock_db):
        mock_db.get_schedule = MagicMock(return_value=_make_schedule_dict())
        resp = scoped_client(["schedules:write"]).patch("/schedules/sched-1", json={"endpoint": "/teams/t1/runs"})
        assert resp.status_code == 403


@pytest.mark.asyncio
async def test_eval_suite_run_under_managed_roles_asks_the_provider(monkeypatch):
    """Under managed roles, scheduling a suite asks evals:write as its route gate does, then run on its agent."""
    from starlette.requests import Request

    from agno.os.routers.run_permissions import _require_endpoint_permission

    app = FastAPI()
    app.state.eval_suites = [EvalSuite(id="s1", cases=(Case(name="c", agent=Agent(id="a1"), input="q", criteria="k"),))]
    request = Request({"type": "http", "app": app})
    request.state.authorization_enabled = True
    request.state.user_id = "alice"
    provider = MagicMock()
    provider.aauthorize_route = AsyncMock(return_value=True)
    provider.acheck = AsyncMock(return_value=True)
    monkeypatch.setattr("agno.os.auth.caller_scopes_are_authoritative", lambda request: False)
    monkeypatch.setattr("agno.os.auth.resolve_authorization_provider", lambda request: provider)

    await _require_endpoint_permission(request, "/eval-suites/s1/runs", "POST")
    evals_ctx, required_scopes = provider.aauthorize_route.call_args.args
    assert (evals_ctx.resource_type, evals_ctx.action, required_scopes) == (None, "write", ["evals:write"])
    ctx = provider.acheck.call_args.args[0]
    assert (ctx.principal_id, ctx.resource_type, ctx.resource_id, ctx.action) == ("alice", "agents", "a1", "run")
    # A query string on the endpoint, such as the run route's db_id, takes the same suite gate.
    provider.acheck.reset_mock()
    await _require_endpoint_permission(request, "/eval-suites/s1/runs?db_id=main-db", "POST")
    assert provider.acheck.call_args.args[0].resource_id == "a1"
    # An unknown suite answers 404, as the suite's run route answers it.
    with pytest.raises(HTTPException) as exc:
        await _require_endpoint_permission(request, "/eval-suites/nope/runs", "POST")
    assert exc.value.status_code == 404
    # A known suite whose agent the caller cannot run answers 403.
    provider.acheck.return_value = False
    with pytest.raises(HTTPException) as exc:
        await _require_endpoint_permission(request, "/eval-suites/s1/runs", "POST")
    assert exc.value.status_code == 403
    provider.acheck.return_value = True
    provider.aauthorize_route.return_value = False
    with pytest.raises(HTTPException) as exc:
        await _require_endpoint_permission(request, "/eval-suites/s1/runs", "POST")
    assert exc.value.status_code == 403
