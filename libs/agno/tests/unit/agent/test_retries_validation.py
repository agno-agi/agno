"""Validation and run-loop guard tests for negative ``retries``."""

from dataclasses import dataclass
from typing import Any, AsyncIterator, Iterator

import pytest

from agno.agent import Agent
from agno.agents.base import BaseExternalAgent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus
from agno.team import Team


class _DummyModel(Model):
    def __init__(self, fail_first: int = 0) -> None:
        super().__init__(id="dummy", name="dummy", provider="test")
        self.fail_first = fail_first
        self.calls = 0

    def __deepcopy__(self, memo: dict) -> "_DummyModel":
        return self

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self.calls += 1
        if self.calls <= self.fail_first:
            raise RuntimeError(f"attempt {self.calls} failed")
        return ModelResponse(content="ok")

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


@dataclass
class _DummyExternalAgent(BaseExternalAgent):
    async def _arun_adapter(self, input: Any, **kwargs: Any) -> str:
        return "ok"

    async def _arun_adapter_stream(self, input: Any, **kwargs: Any) -> AsyncIterator[Any]:
        if False:  # pragma: no cover
            yield None


@pytest.mark.parametrize("bad_retries", [-1, -5])
def test_agent_rejects_negative_retries_at_init(bad_retries: int) -> None:
    with pytest.raises(ValueError, match="retries must be non-negative"):
        Agent(model=_DummyModel(), retries=bad_retries, telemetry=False)


@pytest.mark.parametrize("bad_retries", [-1, -5])
def test_team_rejects_negative_retries_at_init(bad_retries: int) -> None:
    with pytest.raises(ValueError, match="retries must be non-negative"):
        Team(
            members=[Agent(model=_DummyModel(), telemetry=False)],
            model=_DummyModel(),
            retries=bad_retries,
            telemetry=False,
        )


@pytest.mark.parametrize("bad_retries", [-1, -5])
def test_external_agent_rejects_negative_retries_at_init(bad_retries: int) -> None:
    with pytest.raises(ValueError, match="retries must be non-negative"):
        _DummyExternalAgent(id="dummy-ext", retries=bad_retries)


def test_agent_and_team_from_dict_reject_negative_retries() -> None:
    with pytest.raises(ValueError, match="retries must be non-negative"):
        Agent.from_dict({"retries": -1})

    with pytest.raises(ValueError, match="retries must be non-negative"):
        Team.from_dict({"members": [], "retries": -1})


@pytest.mark.parametrize("bad_retries", [-1, -5])
async def test_agent_run_paths_reject_mutated_negative_retries(bad_retries: int) -> None:
    model = _DummyModel()
    agent = Agent(model=model, retries=0, telemetry=False)
    agent.retries = bad_retries

    with pytest.raises(ValueError, match="retries must be non-negative"):
        agent.run("hi")

    with pytest.raises(ValueError, match="retries must be non-negative"):
        await agent.arun("hi")

    with pytest.raises(ValueError, match="retries must be non-negative"):
        list(agent.run("hi", stream=True))

    with pytest.raises(ValueError, match="retries must be non-negative"):
        [chunk async for chunk in agent.arun("hi", stream=True)]

    assert model.calls == 0


@pytest.mark.parametrize("bad_retries", [-1, -5])
async def test_team_run_paths_reject_mutated_negative_retries(bad_retries: int) -> None:
    model = _DummyModel()
    team = Team(
        members=[Agent(model=_DummyModel(), telemetry=False)],
        model=model,
        retries=0,
        telemetry=False,
    )
    team.retries = bad_retries

    with pytest.raises(ValueError, match="retries must be non-negative"):
        team.run("hi")

    with pytest.raises(ValueError, match="retries must be non-negative"):
        await team.arun("hi")

    with pytest.raises(ValueError, match="retries must be non-negative"):
        list(team.run("hi", stream=True))

    with pytest.raises(ValueError, match="retries must be non-negative"):
        [chunk async for chunk in team.arun("hi", stream=True)]

    assert model.calls == 0


@pytest.mark.parametrize("bad_retries", [-1, -5])
async def test_external_agent_run_paths_reject_mutated_negative_retries(bad_retries: int) -> None:
    agent = _DummyExternalAgent(id="dummy-ext", retries=0)
    agent.retries = bad_retries

    with pytest.raises(ValueError, match="retries must be non-negative"):
        agent.run("hi")

    with pytest.raises(ValueError, match="retries must be non-negative"):
        await agent.arun("hi")

    with pytest.raises(ValueError, match="retries must be non-negative"):
        [chunk async for chunk in agent.arun("hi", stream=True)]


def test_zero_and_positive_retries_execute_expected_attempts() -> None:
    model_zero = _DummyModel()
    res_zero = Agent(model=model_zero, retries=0, delay_between_retries=0, telemetry=False).run("hi")
    assert res_zero.status == RunStatus.completed
    assert res_zero.content == "ok"
    assert model_zero.calls == 1

    model_retry = _DummyModel(fail_first=1)
    res_retry = Agent(model=model_retry, retries=1, delay_between_retries=0, telemetry=False).run("hi")
    assert res_retry.status == RunStatus.completed
    assert res_retry.content == "ok"
    assert model_retry.calls == 2
