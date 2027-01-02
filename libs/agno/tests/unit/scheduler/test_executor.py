"""Tests for the ScheduleExecutor."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import unquote

import pytest

from agno.db.schemas.scheduler import (
    COMPONENT_VERSION_METADATA_KEY,
    SCHEDULE_OWNER_HEADER,
    SCHEDULED_RUN_METADATA_KEY,
    Schedule,
)
from agno.scheduler.executor import ScheduleExecutor, _to_form_value


class TestToFormValue:
    def test_bool_true(self):
        assert _to_form_value(True) == "true"

    def test_bool_false(self):
        assert _to_form_value(False) == "false"

    def test_dict(self):
        result = _to_form_value({"key": "value"})
        assert json.loads(result) == {"key": "value"}

    def test_list(self):
        result = _to_form_value([1, 2, 3])
        assert json.loads(result) == [1, 2, 3]

    def test_string(self):
        assert _to_form_value("hello") == "hello"

    def test_int(self):
        assert _to_form_value(42) == "42"


class TestExecutorInit:
    def test_requires_httpx(self):
        with patch("agno.scheduler.executor.httpx", None):
            with pytest.raises(ImportError, match="httpx"):
                ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok")

    def test_strips_trailing_slash(self):
        executor = ScheduleExecutor(base_url="http://localhost:8000/", internal_service_token="tok")
        assert executor.base_url == "http://localhost:8000"

    def test_default_timeout(self):
        executor = ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok")
        assert executor.timeout == 3600

    def test_custom_poll_interval(self):
        executor = ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok", poll_interval=10)
        assert executor.poll_interval == 10


class TestExecutorSimpleRequest:
    """Test _simple_request for non-run endpoints."""

    @pytest.fixture
    def executor(self):
        return ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok")

    @pytest.mark.asyncio
    async def test_simple_get_success(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "OK"

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._simple_request(mock_client, "GET", "http://localhost:8000/config", {}, None)
        assert result["status"] == "success"
        assert result["status_code"] == 200
        assert result["error"] is None

    @pytest.mark.asyncio
    async def test_simple_request_failure(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.text = "Internal Server Error"

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._simple_request(
            mock_client, "POST", "http://localhost:8000/test", {"Content-Type": "application/json"}, {"key": "value"}
        )
        assert result["status"] == "failed"
        assert result["status_code"] == 500
        assert result["error"] == "Executor request failed with status 500"

    @pytest.mark.asyncio
    async def test_simple_request_failure_names_the_detail(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_resp.text = '{"detail": "Agent writer not found"}'
        mock_resp.json = MagicMock(return_value={"detail": "Agent writer not found"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._simple_request(mock_client, "POST", "http://localhost:8000/test", {}, None)
        assert result["error"] == "Executor request failed with status 404: Agent writer not found"

    @pytest.mark.asyncio
    async def test_simple_request_failure_leaves_out_an_html_body(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 503
        mock_resp.text = "<html><body>Service Unavailable</body></html>"
        mock_resp.json = MagicMock(side_effect=ValueError("not json"))

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._simple_request(mock_client, "POST", "http://localhost:8000/test", {}, None)
        assert result["error"] == "Executor request failed with status 503"


class TestExecutorEvalSuiteRun:
    """Test _eval_suite_run: start the suite in the background, then poll its eval run."""

    @pytest.fixture
    def executor(self):
        return ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok", poll_interval=0)

    @staticmethod
    def _resp(status_code, body):
        resp = MagicMock()
        resp.status_code = status_code
        resp.json.return_value = body
        resp.text = str(body)
        return resp

    @staticmethod
    def _eval_run(status, passed=0, failed=0, total=2, **extra):
        summary = {"total": total, "passed": passed, "failed": failed, "status": status}
        return {"id": "eval-1", "eval_data": {"summary": summary, "cases": [], **extra}}

    @pytest.mark.asyncio
    async def test_failing_suite_is_a_failed_run_linked_to_its_eval_run(self, executor):
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[
                self._resp(202, self._eval_run("RUNNING")),
                self._resp(200, self._eval_run("RUNNING")),
                self._resp(200, self._eval_run("FAIL", passed=1, failed=1)),
            ]
        )

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 60)
        assert result["status"] == "failed"
        assert result["error"] == "1 of 2 cases failed"
        assert result["run_id"] == "eval-1"
        post, poll = mock_client.request.call_args_list[0], mock_client.request.call_args_list[1]
        assert post.kwargs["params"] == {"background": "true"}
        assert poll.args[:2] == ("GET", "http://localhost:8000/eval-runs/eval-1")

    @pytest.mark.asyncio
    async def test_suite_on_a_named_db_is_started_and_polled_on_that_db(self, executor):
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[self._resp(202, self._eval_run("RUNNING")), self._resp(200, self._eval_run("PASS", passed=2))]
        )

        result = await executor._eval_suite_run(
            mock_client, "http://localhost:8000/eval-suites/s/runs?db_id=main-db", {}, None, 60
        )
        assert result["status"] == "success"
        post, poll = mock_client.request.call_args_list[0], mock_client.request.call_args_list[1]
        assert post.kwargs["params"] == {"db_id": "main-db", "background": "true"}
        assert poll.kwargs["params"] == {"db_id": "main-db"}

    @pytest.mark.asyncio
    async def test_passing_suite_is_a_successful_run(self, executor):
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[self._resp(202, self._eval_run("RUNNING")), self._resp(200, self._eval_run("PASS", passed=2))]
        )

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 60)
        assert result["status"] == "success"
        assert result["error"] is None
        assert result["run_id"] == "eval-1"

    @pytest.mark.asyncio
    async def test_suite_that_errors_is_a_failed_run_with_its_error(self, executor):
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[
                self._resp(202, self._eval_run("RUNNING")),
                self._resp(200, self._eval_run("ERROR", error="judge unavailable")),
            ]
        )

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 60)
        assert result["status"] == "failed"
        assert result["error"] == "judge unavailable"

    @pytest.mark.asyncio
    async def test_cancelled_suite_is_a_cancelled_run(self, executor):
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[self._resp(202, self._eval_run("RUNNING")), self._resp(200, self._eval_run("CANCELLED"))]
        )

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 60)
        assert result["status"] == "cancelled"
        assert result["error"] == "Eval suite run was cancelled"

    @pytest.mark.asyncio
    async def test_suite_that_outlasts_the_schedule_timeout_keeps_its_eval_run(self, executor):
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=self._resp(202, self._eval_run("RUNNING")))

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 0)
        assert result["status"] == "failed"
        assert result["error"] == "Polling timed out after 0s for eval run eval-1"
        assert result["run_id"] == "eval-1"
        # The suite is still running, so a retry would start a second one beside it.
        assert result["retryable"] is False

    @pytest.mark.asyncio
    async def test_deleted_suite_run_ends_the_schedule_run_cancelled(self, executor):
        """Deleting a running suite run cancels it, so the schedule run stops polling and ends cancelled."""
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[
                self._resp(202, self._eval_run("RUNNING")),
                self._resp(200, self._eval_run("RUNNING")),
                self._resp(404, {"detail": "Eval run with id 'eval-1' not found"}),
            ]
        )

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 1)
        assert result["status"] == "cancelled"
        assert result["error"] == "Eval run eval-1 was deleted before the schedule read its result"
        assert result["run_id"] == "eval-1"
        assert mock_client.request.await_count == 3

    @pytest.mark.asyncio
    async def test_poll_refused_after_the_suite_started_is_not_retried(self, executor):
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[self._resp(202, self._eval_run("RUNNING")), self._resp(403, {"detail": "Forbidden"})]
        )

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 60)
        assert result["status"] == "failed"
        assert result["run_id"] == "eval-1"
        assert result["retryable"] is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "final,starts,error",
        [
            # A FAIL is the suite's verdict: running it again costs the same model calls for the same answer.
            (
                {
                    "status": "FAIL",
                    "passed": 1,
                    "failed": 1,
                    "cases": [{"error": None}, {"error": "skipped", "skipped": True}],
                },
                1,
                "1 of 2 cases failed",
            ),
            # A case that could not run has no verdict yet.
            (
                {"status": "FAIL", "passed": 1, "failed": 1, "cases": [{"error": "setup: RuntimeError: db is down"}]},
                3,
                "1 of 2 cases failed",
            ),
            # An ERROR is a run that did not finish, so it is retried like a failed agent run.
            ({"status": "ERROR", "error": "judge unavailable"}, 3, "judge unavailable"),
        ],
    )
    async def test_only_a_suite_without_a_verdict_is_retried(self, executor, final, starts, error):
        posts = []

        async def request(method, url, **kwargs):
            if method == "POST":
                posts.append(url)
                return self._resp(202, self._eval_run("RUNNING"))
            return self._resp(200, self._eval_run(**final))

        mock_client = AsyncMock()
        mock_client.request = request
        mock_db = MagicMock()
        schedule = {
            "id": "sched-1",
            "name": "nightly-suite",
            "cron_expr": "0 2 * * *",
            "timezone": "UTC",
            "endpoint": "/eval-suites/s/runs",
            "method": "POST",
            "payload": None,
            "max_retries": 2,
            "retry_delay_seconds": 1,
        }

        with (
            patch.object(executor, "_get_client", new=AsyncMock(return_value=mock_client)),
            patch("agno.scheduler.executor.asyncio.sleep", new=AsyncMock()),
        ):
            result = await executor.execute(schedule, mock_db)

        assert len(posts) == starts
        assert mock_db.create_schedule_run.call_count == starts
        assert result["status"] == "failed"
        assert result["error"] == error

    @pytest.mark.asyncio
    async def test_suite_endpoint_is_started_in_the_background(self, executor):
        schedule = Schedule(
            id="s1",
            name="nightly-suite",
            cron_expr="0 0 * * *",
            endpoint="/eval-suites/math/runs",
            method="POST",
            payload={"tag": "smoke"},
        )
        with patch.object(executor, "_eval_suite_run", new=AsyncMock(return_value={})) as suite_run:
            await executor._call_endpoint(schedule)

        assert suite_run.await_args.args[1] == "http://localhost:8000/eval-suites/math/runs"
        assert suite_run.await_args.args[3] == {"tag": "smoke"}

    @pytest.mark.asyncio
    async def test_saved_suite_uses_the_verdict_and_retains_the_run_id(self, executor):
        payload = {"agent_id": "math", "revision": 2}
        schedule = Schedule(
            id="s1",
            name="nightly",
            cron_expr="0 0 * * *",
            endpoint="/saved-eval-suites/math/runs?db_id=quality",
            method="POST",
            payload=payload,
        )
        client = AsyncMock()
        client.request.side_effect = [
            self._resp(202, self._eval_run("RUNNING")),
            self._resp(200, self._eval_run("FAIL", passed=1, failed=1)),
        ]
        with patch.object(executor, "_get_client", return_value=client):
            result = await executor._call_endpoint(schedule)
        assert result["status"] == "failed" and result["run_id"] == "eval-1"
        assert result["error"] == "1 of 2 cases failed"
        post, poll = client.request.call_args_list
        assert post.kwargs["json"] == payload
        assert post.kwargs["params"] == {"background": "true", "db_id": "quality"}
        assert poll.kwargs["params"] == {"db_id": "quality"}

    @pytest.mark.asyncio
    async def test_suite_endpoint_on_a_named_db_is_started_in_the_background(self, executor):
        schedule = Schedule(
            id="s1",
            name="nightly-suite",
            cron_expr="0 0 * * *",
            endpoint="/eval-suites/math/runs?db_id=main-db",
            method="POST",
        )
        with patch.object(executor, "_eval_suite_run", new=AsyncMock(return_value={})) as suite_run:
            await executor._call_endpoint(schedule)

        assert suite_run.await_args.args[1] == "http://localhost:8000/eval-suites/math/runs?db_id=main-db"

    @pytest.mark.asyncio
    async def test_posted_suite_endpoint_is_started_in_the_background(self, executor):
        payload = {"name": "nightly", "cases": [{"name": "mul", "agent_id": "math", "input": "17 * 23"}]}
        schedule = Schedule(
            id="s1",
            name="nightly-posted-suite",
            cron_expr="0 0 * * *",
            endpoint="/eval-suites",
            method="POST",
            payload=payload,
        )
        with patch.object(executor, "_eval_suite_run", new=AsyncMock(return_value={})) as suite_run:
            await executor._call_endpoint(schedule)

        assert suite_run.await_args.args[1] == "http://localhost:8000/eval-suites"
        assert suite_run.await_args.args[3] == payload

    @pytest.mark.asyncio
    async def test_suite_run_that_cannot_be_read_for_a_while_is_polled_again(self, executor):
        """A failed read answers 5xx while the suite goes on, so it does not end the run."""
        mock_client = AsyncMock()
        mock_client.request = AsyncMock(
            side_effect=[
                self._resp(202, self._eval_run("RUNNING")),
                self._resp(200, self._eval_run("RUNNING")),
                ConnectionError("reset"),
                self._resp(500, {"detail": "relation does not exist"}),
                self._resp(200, self._eval_run("PASS", passed=2)),
            ]
        )

        result = await executor._eval_suite_run(mock_client, "http://localhost:8000/eval-suites/s/runs", {}, None, 60)
        assert result["status"] == "success"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("endpoint", ["/eval-suites/", "/eval-suites?db_id=main-db"])
    async def test_posted_suite_endpoint_with_a_slash_or_a_query_is_started_in_the_background(self, executor, endpoint):
        schedule = Schedule(
            id="s1", name="nightly-posted-suite", cron_expr="0 0 * * *", endpoint=endpoint, method="POST"
        )
        with patch.object(executor, "_eval_suite_run", new=AsyncMock(return_value={})) as suite_run:
            await executor._call_endpoint(schedule)

        assert suite_run.await_args.args[1] == f"http://localhost:8000{endpoint}"


class TestExecutorBackgroundRun:
    """Test _background_run for run endpoints."""

    @pytest.fixture
    def executor(self):
        return ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok", poll_interval=0)

    @pytest.mark.asyncio
    async def test_background_run_submit_failure(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 422
        mock_resp.text = "Unprocessable"

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._background_run(
            mock_client,
            "http://localhost:8000/agents/a1/runs",
            {},
            {"message": "hi"},
            "agents",
            "a1",
            60,
        )
        assert result["status"] == "failed"
        assert result["status_code"] == 422

    @pytest.mark.asyncio
    async def test_background_run_invalid_json(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "not json"
        mock_resp.json = MagicMock(side_effect=json.JSONDecodeError("", "", 0))

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._background_run(
            mock_client,
            "http://localhost:8000/agents/a1/runs",
            {},
            {"message": "hi"},
            "agents",
            "a1",
            60,
        )
        assert result["status"] == "failed"
        assert "Invalid JSON" in result["error"]

    @pytest.mark.asyncio
    async def test_background_run_missing_run_id(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"session_id": "s1"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._background_run(
            mock_client,
            "http://localhost:8000/agents/a1/runs",
            {},
            {},
            "agents",
            "a1",
            60,
        )
        assert result["status"] == "failed"
        assert "Missing run_id" in result["error"]


class TestExecutorPollRun:
    """Test _poll_run status polling."""

    @pytest.fixture
    def executor(self):
        return ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok", poll_interval=0)

    @pytest.mark.asyncio
    async def test_poll_completed(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"status": "COMPLETED"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", 60)
        assert result["status"] == "success"
        assert result["run_id"] == "run-1"
        assert result["session_id"] == "sess-1"

    @pytest.mark.asyncio
    async def test_poll_error(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"status": "ERROR", "error": "OOM"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", 60)
        assert result["status"] == "failed"
        assert result["error"] == "OOM"

    @pytest.mark.asyncio
    async def test_poll_cancelled(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"status": "CANCELLED"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", 60)
        assert result["status"] == "cancelled"
        assert "cancelled" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_poll_paused(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"status": "PAUSED"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", 60)
        assert result["status"] == "paused"
        assert result["error"] is None

    @pytest.mark.asyncio
    async def test_poll_timeout(self, executor):
        """Polling should return failed when timeout is exceeded."""
        # Always return a non-terminal status
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"status": "RUNNING"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        # Use a very short timeout (already expired)
        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", timeout_seconds=0)
        assert result["status"] == "failed"
        assert "timed out" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_poll_skips_404(self, executor):
        """404 responses should be retried (run not yet visible)."""
        call_count = 0

        async def mock_request(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            resp = MagicMock()
            if call_count < 3:
                resp.status_code = 404
            else:
                resp.status_code = 200
                resp.json = MagicMock(return_value={"status": "COMPLETED"})
            return resp

        mock_client = AsyncMock()
        mock_client.request = mock_request

        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", 60)
        assert result["status"] == "success"
        assert call_count == 3

    @pytest.mark.asyncio
    async def test_poll_failure_leaves_out_an_html_body(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 502
        mock_resp.text = "<html><body><h1>502 Bad Gateway</h1></body></html>"
        mock_resp.json = MagicMock(side_effect=ValueError("not json"))

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", 60)
        assert result["status"] == "failed"
        assert result["status_code"] == 502
        assert result["error"] == "Executor request failed with status 502"
        assert result["run_id"] == "run-1"
        assert result["session_id"] == "sess-1"

    @pytest.mark.asyncio
    async def test_poll_failure_names_the_detail(self, executor):
        mock_resp = MagicMock()
        mock_resp.status_code = 403
        mock_resp.text = '{"detail": "Not allowed to read run run-1"}'
        mock_resp.json = MagicMock(return_value={"detail": "Not allowed to read run run-1"})

        mock_client = AsyncMock()
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await executor._poll_run(mock_client, {}, "agents", "a1", "run-1", "sess-1", 60)
        assert result["error"] == "Executor request failed with status 403: Not allowed to read run run-1"


class TestExecutorExecute:
    """Test the full execute() flow with mocked DB and endpoint."""

    @pytest.fixture
    def executor(self):
        return ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok", poll_interval=0)

    @pytest.fixture
    def mock_db(self):
        db = MagicMock()
        db.create_schedule_run = MagicMock()
        db.update_schedule_run = MagicMock()
        db.release_schedule = MagicMock()
        db.update_schedule = MagicMock()
        return db

    @pytest.fixture
    def simple_schedule(self):
        return {
            "id": "sched-1",
            "name": "test-schedule",
            "cron_expr": "* * * * *",
            "timezone": "UTC",
            "endpoint": "/config",
            "method": "GET",
            "payload": None,
            "max_retries": 0,
            "retry_delay_seconds": 60,
        }

    @pytest.mark.asyncio
    async def test_execute_simple_success(self, executor, mock_db, simple_schedule):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "OK"

        with patch("agno.scheduler.executor.httpx") as mock_httpx:
            mock_client = AsyncMock()
            mock_client.request = AsyncMock(return_value=mock_resp)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_httpx.AsyncClient.return_value = mock_client
            mock_httpx.Timeout = MagicMock()

            result = await executor.execute(simple_schedule, mock_db)

        assert result["status"] == "success"
        mock_db.create_schedule_run.assert_called_once()
        mock_db.update_schedule_run.assert_called_once()
        mock_db.release_schedule.assert_called_once()

    @pytest.mark.asyncio
    async def test_execute_cancellation(self, executor, mock_db, simple_schedule):
        """CancelledError should mark the run as cancelled and re-raise."""

        async def cancel_endpoint(*args, **kwargs):
            raise asyncio.CancelledError()

        with patch.object(executor, "_call_endpoint", side_effect=cancel_endpoint):
            with pytest.raises(asyncio.CancelledError):
                await executor.execute(simple_schedule, mock_db)

        # Should have recorded the cancellation in the run
        mock_db.update_schedule_run.assert_called()
        cancel_call = mock_db.update_schedule_run.call_args
        assert cancel_call[1]["status"] == "cancelled"


class TestScheduleOwnerAttribution:
    """Test that the schedule owner, not the payload, decides who a scheduled call runs as."""

    @pytest.fixture
    def executor(self):
        return ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok")

    @staticmethod
    def _schedule(**overrides):
        defaults = {
            "id": "sched-1",
            "name": "nightly",
            "cron_expr": "0 0 * * *",
            "endpoint": "/agents/my-agent/runs",
            "method": "POST",
        }
        defaults.update(overrides)
        return Schedule(**defaults)

    @staticmethod
    async def _headers_sent(executor, schedule):
        """Run _call_endpoint for a non-run endpoint and return the headers."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "OK"

        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.request = AsyncMock(return_value=mock_resp)
        executor._client = mock_client

        await executor._call_endpoint(schedule)
        return mock_client.request.call_args.kwargs["headers"]

    @pytest.mark.asyncio
    async def test_payload_user_id_cannot_impersonate_the_owner(self, executor):
        schedule = self._schedule(user_id="alice", payload={"message": "hi", "user_id": "victim"})
        with patch.object(executor, "_background_run", new=AsyncMock(return_value={})) as bg:
            await executor._call_endpoint(schedule)

        assert bg.await_args.args[3]["user_id"] == "alice"

    @pytest.mark.asyncio
    async def test_unowned_schedule_sends_no_user_id(self, executor):
        schedule = self._schedule(user_id=None, payload={"message": "hi", "user_id": "victim"})
        with patch.object(executor, "_background_run", new=AsyncMock(return_value={})) as bg:
            await executor._call_endpoint(schedule)

        assert "user_id" not in bg.await_args.args[3]

    @pytest.mark.asyncio
    async def test_owner_header_is_sent_on_run_endpoints(self, executor):
        schedule = self._schedule(user_id="alice", payload={"message": "hi"})
        with patch.object(executor, "_background_run", new=AsyncMock(return_value={})) as bg:
            await executor._call_endpoint(schedule)

        assert bg.await_args.args[2][SCHEDULE_OWNER_HEADER] == "alice"

    @pytest.mark.asyncio
    async def test_owner_header_is_sent_on_non_run_endpoints(self, executor):
        schedule = self._schedule(user_id="alice", endpoint="/schedules/someone-elses", method="DELETE")
        headers = await self._headers_sent(executor, schedule)

        assert headers[SCHEDULE_OWNER_HEADER] == "alice"

    @pytest.mark.asyncio
    async def test_unowned_schedule_sends_no_owner_header(self, executor):
        schedule = self._schedule(user_id=None, endpoint="/schedules/someone-elses", method="DELETE")
        headers = await self._headers_sent(executor, schedule)

        assert SCHEDULE_OWNER_HEADER not in headers

    @pytest.mark.asyncio
    @pytest.mark.parametrize("owner", ["alice smith", "user/1", "ünicode", " padded "])
    async def test_owner_is_percent_encoded_for_the_hop(self, executor, owner):
        """Header values must be latin-1 and survive whitespace stripping, so the owner is encoded."""
        schedule = self._schedule(user_id=owner, endpoint="/config", method="GET")
        headers = await self._headers_sent(executor, schedule)

        raw = headers[SCHEDULE_OWNER_HEADER]
        raw.encode("latin-1")  # raises if the owner rode along un-encoded
        assert unquote(raw) == owner

    @pytest.mark.asyncio
    async def test_empty_string_owner_is_forwarded_not_dropped(self, executor):
        """The guard is ``is not None``, so an owner of ``""`` rides along instead of being dropped."""
        schedule = self._schedule(user_id="", endpoint="/config", method="GET")
        headers = await self._headers_sent(executor, schedule)

        assert headers[SCHEDULE_OWNER_HEADER] == ""

    @pytest.mark.asyncio
    async def test_empty_string_owner_reaches_the_run_payload(self, executor):
        schedule = self._schedule(user_id="", payload={"message": "hi", "user_id": "victim"})
        with patch.object(executor, "_background_run", new=AsyncMock(return_value={})) as bg:
            await executor._call_endpoint(schedule)

        assert bg.await_args.args[3]["user_id"] == ""
        assert bg.await_args.args[2][SCHEDULE_OWNER_HEADER] == ""


class TestForwardedMetadataIsAlwaysAcceptable:
    """A stored payload must never make a schedule fail on every tick.

    Run endpoints take ``metadata`` as a JSON object and answer 4xx for
    anything else. The executor forwards stored payloads verbatim, so a
    schedule created with a non-object metadata -- accepted at create time,
    and accepted by the run routes before this contract tightened -- would
    fail every attempt of every tick with no tick able to repair it.
    """

    @pytest.fixture
    def executor(self):
        return ScheduleExecutor(base_url="http://localhost:8000", internal_service_token="tok", poll_interval=0)

    async def _forwarded(self, executor, metadata):
        """The form payload the executor would send to a run endpoint."""
        captured = {}

        async def _capture(client, url, headers, payload, resource_type, resource_id, timeout_seconds):
            captured.update(payload)
            return {"status": "success"}

        schedule = Schedule(
            id="sched-1",
            name="s",
            endpoint="/agents/a1/runs",
            method="POST",
            cron_expr="* * * * *",
            payload={"message": "hi", "metadata": metadata},
        )
        with patch.object(executor, "_get_client", AsyncMock(return_value=MagicMock())):
            with patch.object(executor, "_background_run", side_effect=_capture):
                await executor._call_endpoint(schedule)
        return captured

    # These schedules carry no saved authority, so the executor adds its mark that the run is a
    # scheduled one. A dropped metadata leaves the mark alone.
    MARK = {SCHEDULED_RUN_METADATA_KEY: True}

    @pytest.mark.asyncio
    async def test_a_json_array_metadata_is_dropped(self, executor):
        assert json.loads((await self._forwarded(executor, '["tag"]'))["metadata"]) == self.MARK

    @pytest.mark.asyncio
    async def test_a_decoded_list_metadata_is_dropped(self, executor):
        assert json.loads((await self._forwarded(executor, ["tag"]))["metadata"]) == self.MARK

    @pytest.mark.asyncio
    async def test_a_scalar_metadata_is_dropped(self, executor):
        assert json.loads((await self._forwarded(executor, "hello"))["metadata"]) == self.MARK

    @pytest.mark.asyncio
    async def test_an_object_metadata_still_rides(self, executor):
        forwarded = await self._forwarded(executor, {"team": "growth"})
        assert json.loads(forwarded["metadata"]) == {"team": "growth", **self.MARK}

    @pytest.mark.asyncio
    async def test_the_reserved_version_key_is_still_stripped(self, executor):
        forwarded = await self._forwarded(executor, {"team": "growth", COMPONENT_VERSION_METADATA_KEY: 7})
        assert json.loads(forwarded["metadata"]) == {"team": "growth", **self.MARK}
