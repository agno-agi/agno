"""Exercise real AgentOS routes, session storage, authentication and background workers offline."""

import os
from uuid import uuid4

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from agno.agent import Agent
from agno.client import AgentOSClient, Wait
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, QueueConfig
from agno.os.public import PublicSurface
from agno.os.settings import AgnoAPISettings
from agno.run.base import RunStatus
from agno.team import Team
from agno.workflow import Step, StepInput, StepOutput, Workflow


class OfflineModel(Model):
    def invoke(self, *args, **kwargs):
        return ModelResponse(role="assistant", content="done", response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke()

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke()

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke()

    def parse_args(self, *args, **kwargs):
        return {}

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


@pytest.fixture(params=["sqlite", "postgres"])
def storage(request, tmp_path):
    if request.param == "sqlite":
        db = SqliteDb(db_file=str(tmp_path / "runs.db"))
        yield db, None
        db.close()
        return

    schema = "client_runs_" + uuid4().hex
    db = PostgresDb(
        db_url=os.getenv("AGNO_TEST_POSTGRES_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"), db_schema=schema
    )
    try:
        with db.db_engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    except OperationalError:
        db.close()
        if "AGNO_TEST_POSTGRES_URL" in os.environ:
            raise
        pytest.skip("Local PostgreSQL unavailable")
    try:
        yield db, QueueConfig(durable=True, db=db, poll_interval=0.05)
    finally:
        with db.db_engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        db.close()


def make_app(db, queue):
    agent = Agent(id="assistant", model=OfflineModel(id="offline", provider="test"), db=db, telemetry=False)
    team = Team(
        id="research-team", members=[agent], model=OfflineModel(id="offline", provider="test"), db=db, telemetry=False
    )
    workflow = Workflow(id="qa-workflow", steps=[Step(name="Answer", agent=agent)], db=db, telemetry=False)
    return AgentOS(
        agents=[agent],
        teams=[team],
        workflows=[workflow],
        db=db,
        queue=queue,
        settings=AgnoAPISettings(os_security_key="local-test-key", metrics_calculation_enabled=False),
        telemetry=False,
    ).get_app()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind,component", [("agent", "assistant"), ("team", "research-team"), ("workflow", "qa-workflow")]
)
async def test_background_lifecycle(storage, kind, component, monkeypatch):
    db, queue = storage
    app = make_app(db, queue)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        monkeypatch.setattr("agno.client.os.get_default_async_client", lambda: http)
        token = await http.post(
            "/service-accounts",
            headers={"Authorization": "Bearer local-test-key"},
            json={
                "name": "runner",
                "scopes": [{"scope": f"{kind}s:{component}:run"}, {"scope": f"{kind}s:{component}:read"}],
            },
        )
        token.raise_for_status()
        headers = {"Authorization": "Bearer " + token.json()["token"]}
        client = AgentOSClient("http://test", headers=headers)
        await client.wait_until_ready(timeout=2)
        submit = getattr(client, f"run_{kind}")
        ticket = await submit(component, "hello", background=True, headers={"Idempotency-Key": "once"})
        assert ticket.run_id and ticket.session_id
        ids = (component, ticket.run_id, ticket.session_id)
        reader = AgentOSClient("http://test", headers=headers)
        run = await getattr(reader, f"wait_for_{kind}_run")(*ids, timeout=10, poll_interval=0.03)
        run.raise_for_status()
        assert run.content == "done"
        if kind == "workflow":
            assert run.step_results[0].explicit_success is True
        get_run = getattr(reader, f"get_{kind}_run")
        assert (await get_run(*ids)).status == RunStatus.completed
        with pytest.raises(httpx.HTTPStatusError) as exc:
            await get_run(*ids, headers={"authorization": "Bearer wrong"})
        assert exc.value.response.status_code in (401, 403)
        with pytest.raises(httpx.HTTPStatusError) as exc:
            await get_run(component, ticket.run_id, "another-session")
        assert exc.value.response.status_code == 404
        if queue:
            assert await app.state.queue_worker.store.get_job(ticket.run_id)
            replay = await submit(
                component,
                "hello",
                background=Wait(timeout=5),
                headers={"Idempotency-Key": "once"},
            )
            assert replay.run_id == ticket.run_id and replay.content == "done"


class FailsOnce(OfflineModel):
    calls = 0

    async def ainvoke(self, *args, **kwargs):
        type(self).calls += 1
        if type(self).calls == 1:
            raise RuntimeError("temporary failure")
        return self.invoke()


@pytest.mark.asyncio
@pytest.mark.parametrize("storage", ["postgres"], indirect=True)
@pytest.mark.parametrize("kind", ["agent", "team"])
async def test_wait_outlasts_a_queue_retry(storage, kind, monkeypatch):
    db, _ = storage
    monkeypatch.setattr(FailsOnce, "calls", 0)
    model = FailsOnce(id="offline", provider="test")
    agent = Agent(id="flaky", model=model if kind == "agent" else OfflineModel(id="offline"), db=db, telemetry=False)
    team = Team(id="flaky", members=[agent], model=model, db=db, telemetry=False)
    queue = QueueConfig(durable=True, db=db, poll_interval=0.05, max_attempts=2)
    app = AgentOS(
        **({"agents": [agent]} if kind == "agent" else {"teams": [team]}), db=db, queue=queue, telemetry=False
    ).get_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        monkeypatch.setattr("agno.client.os.get_default_async_client", lambda: http)
        monkeypatch.setattr(app.state.queue_worker, "_retry_delay", lambda attempt: 1)
        run = await getattr(AgentOSClient("http://test"), f"run_{kind}")(
            "flaky", "go", background=Wait(timeout=15, poll_interval=0.03)
        )
        assert run.status is RunStatus.completed and run.content == "done"
        assert (await app.state.queue_worker.store.get_job(run.run_id))["attempt"] == 2


@pytest.mark.asyncio
async def test_custom_workflow_receives_legacy_wait_options(tmp_path, monkeypatch):
    def custom(wait, timeout, poll_interval, wait_for_completion, wait_timeout, wait_poll_interval):
        return f"{wait}/{timeout}/{poll_interval}/{wait_for_completion}/{wait_timeout}/{wait_poll_interval}"

    db = SqliteDb(db_file=str(tmp_path / "custom.db"))
    workflow = Workflow(id="custom", steps=custom, db=db, telemetry=False)
    app = AgentOS(workflows=[workflow], db=db, telemetry=False).get_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        monkeypatch.setattr("agno.client.os.get_default_async_client", lambda: http)
        run = await AgentOSClient("http://test").run_workflow(
            "custom",
            "go",
            wait=True,
            timeout=3,
            poll_interval=7,
            wait_for_completion=True,
            wait_timeout=12,
            wait_poll_interval=2,
        )
        assert run.content == "True/3/7/True/12/2"
    db.close()


class PublishRequest(BaseModel):
    title: str
    draft: bool = False


@pytest.mark.asyncio
async def test_typed_background_workflow(storage, monkeypatch):
    db, queue = storage

    def publish(step_input: StepInput) -> StepOutput:
        request = step_input.input
        assert isinstance(request, PublishRequest)
        assert request.draft is False
        return StepOutput(content=f"Published {request.title}", success=True)

    workflow = Workflow(
        id="release",
        input_schema=PublishRequest,
        steps=[Step(name="publish", executor=publish, max_retries=0)],
        db=db,
        telemetry=False,
    )
    public = PublicSurface(workflows=[workflow]) if isinstance(db, PostgresDb) else None
    app = AgentOS(
        id="publisher",
        workflows=[workflow],
        db=db,
        queue=queue,
        public=public,
        internal_service_token="local-test-token",
        telemetry=False,
    ).get_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        monkeypatch.setattr("agno.client.os.get_default_async_client", lambda: http)
        client = AgentOSClient("http://test")
        await client.wait_until_ready(path="/readyz" if public else "/health", timeout=5, poll_interval=0.05)
        run = await client.run_workflow(
            workflow_id="release",
            message=PublishRequest(title="Café"),
            headers={"Authorization": "Bearer local-test-token"},
            background=Wait(timeout=10, poll_interval=0.05),
        )
        run.raise_for_status(expected_steps=["publish"])
        assert run.content == run.step_results[0].content == "Published Café"
        if queue:
            assert await app.state.queue_worker.store.get_job(run.run_id)
