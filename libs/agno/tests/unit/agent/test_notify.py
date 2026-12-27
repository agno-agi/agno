"""`Agent(notify=...)`: one notification per run, after it is stored, saying how it ended."""

import asyncio
import sys
import threading
from copy import deepcopy
from typing import Any, List

import pytest
from pydantic import BaseModel, Field

from agno.agent import Agent, _run
from agno.db.in_memory import InMemoryDb
from agno.exceptions import CheckTrigger, OutputCheckError, RunCancelledException
from agno.models.base import Model
from agno.models.decision import DecisionModel
from agno.models.response import ModelResponse
from agno.notifiers import Notifier
from agno.run import RunContext
from agno.run.agent import RunOutput
from agno.run.background import await_background_runs
from agno.run.base import RunStatus
from agno.tools import tool

MODES = ["sync", "sync_stream", "async", "async_stream"]


class ScriptedModel(Model):
    """Plays one step per model call: text to answer, a dict to call a tool, or an exception to raise."""

    def __init__(self, *steps: Any):
        super().__init__(id="scripted", name="scripted", provider="test")
        self.steps = list(steps)

    def _next(self) -> ModelResponse:
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, dict):
            return ModelResponse(role="assistant", tool_calls=[step])
        return ModelResponse(role="assistant", content=step)

    def invoke(self, *args, **kwargs):
        return self._next()

    async def ainvoke(self, *args, **kwargs):
        return self._next()

    def invoke_stream(self, *args, **kwargs):
        yield self._next()

    async def ainvoke_stream(self, *args, **kwargs):
        yield self._next()

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


class Recorder(Notifier):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.seen: List[tuple] = []

    def notify(self, run_output, agent):
        stored = agent.get_run_output(run_id=run_output.run_id, session_id=run_output.session_id)
        self.seen.append((run_output.status, stored.status if stored else None))


ALL = ["completed", "error", "paused", "cancelled"]


@tool(requires_confirmation=True)
def deploy() -> str:
    """Deploy."""
    return "deployed"


DEPLOY_CALL = {"id": "c1", "type": "function", "function": {"name": "deploy", "arguments": "{}"}}


def make_agent(*steps, **kwargs) -> Agent:
    return Agent(name="Bot", model=ScriptedModel(*steps), db=InMemoryDb(), telemetry=False, **kwargs)


def run(agent: Agent, mode: str) -> None:
    async def drain():
        async for _ in agent.arun("hi", session_id="s", stream=True, stream_events=True):
            pass

    if mode == "sync":
        agent.run("hi", session_id="s")
    elif mode == "sync_stream":
        list(agent.run("hi", session_id="s", stream=True, stream_events=True))
    elif mode == "async":
        asyncio.run(agent.arun("hi", session_id="s"))
    else:
        asyncio.run(drain())


def resume(agent: Agent, mode: str) -> None:
    paused = agent.get_last_run_output(session_id="s")
    for requirement in paused.requirements:
        requirement.confirm()
    kwargs = dict(run_id=paused.run_id, requirements=paused.requirements, session_id="s")

    async def drain():
        async for _ in agent.acontinue_run(**kwargs, stream=True, stream_events=True):
            pass

    if mode == "sync":
        agent.continue_run(**kwargs)
    elif mode == "sync_stream":
        list(agent.continue_run(**kwargs, stream=True, stream_events=True))
    elif mode == "async":
        asyncio.run(agent.acontinue_run(**kwargs))
    else:
        asyncio.run(drain())


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    "step, status",
    [
        ("done", RunStatus.completed),
        (RuntimeError("boom"), RunStatus.error),
        (RunCancelledException("stop"), RunStatus.cancelled),
    ],
)
def test_notifies_once_after_the_run_is_stored(mode, step, status):
    recorder = Recorder(on=ALL)
    run(make_agent(step, notify=recorder), mode)
    assert recorder.seen == [(status, status)]


@pytest.mark.parametrize("mode", MODES)
def test_pause_and_resume_each_notify_once(mode):
    recorder = Recorder()
    agent = make_agent(DEPLOY_CALL, "done", tools=[deploy], notify=recorder)
    run(agent, mode)
    assert recorder.seen == [(RunStatus.paused, RunStatus.paused)]
    resume(agent, mode)
    assert recorder.seen[1:] == [(RunStatus.completed, RunStatus.completed)]


@pytest.mark.parametrize("mode", MODES)
def test_failed_resume_notifies_error(mode):
    recorder = Recorder()
    agent = make_agent(DEPLOY_CALL, RuntimeError("boom"), tools=[deploy], notify=recorder)
    run(agent, mode)
    resume(agent, mode)
    assert [status for status, _ in recorder.seen] == [RunStatus.paused, RunStatus.error]


@pytest.mark.parametrize("mode", MODES)
def test_retry_that_succeeds_notifies_once(mode):
    recorder = Recorder()
    run(make_agent(RuntimeError("boom"), "done", retries=1, delay_between_retries=0, notify=recorder), mode)
    assert recorder.seen == [(RunStatus.completed, RunStatus.completed)]


@pytest.mark.parametrize("mode", MODES)
def test_failed_output_check_notifies_error(mode):
    def reject(run_output):
        raise OutputCheckError("no", check_trigger=CheckTrigger.OUTPUT_NOT_ALLOWED)

    recorder = Recorder()
    run(make_agent("done", post_hooks=[reject], notify=recorder), mode)
    assert recorder.seen == [(RunStatus.error, RunStatus.error)]


@pytest.mark.parametrize("mode", ["async", "async_stream"])
def test_unloadable_session_notifies_error(mode, monkeypatch):
    # With a sync db the session is read before the run starts, and the caller gets the exception
    async def fail(*args, **kwargs):
        raise RuntimeError("db down")

    seen = []
    agent = make_agent("done", notify=lambda run_output: seen.append(run_output.status))
    monkeypatch.setattr("agno.agent._init.has_async_db", lambda agent: True)
    monkeypatch.setattr("agno.agent._storage.aread_or_create_session", fail)
    run(agent, mode)
    assert seen == [RunStatus.error]


def test_refused_continue_does_not_repeat_the_last_notification():
    recorder = Recorder()
    agent = make_agent(DEPLOY_CALL, tools=[deploy], notify=recorder)
    run(agent, "sync")
    paused = agent.get_last_run_output(session_id="s")

    with pytest.raises(Exception):
        asyncio.run(agent.acontinue_run(run_id="missing", requirements=paused.requirements, session_id="s"))
    assert [status for status, _ in recorder.seen] == [RunStatus.paused]


def test_cancelled_is_opt_in_and_on_filters():
    default, errors_only = Recorder(), Recorder(on=["error"])
    run(make_agent(RunCancelledException("stop"), notify=[default, errors_only]), "sync")
    assert default.seen == errors_only.seen == []
    run(make_agent("done", notify=[default, errors_only]), "sync")
    assert len(default.seen) == 1 and errors_only.seen == []


def test_unknown_outcome_is_rejected():
    with pytest.raises(ValueError, match="finished"):
        Recorder(on=["finished"])


@pytest.mark.parametrize("mode", MODES)
def test_failing_notifier_changes_nothing_and_does_not_stop_the_rest(mode):
    def broken(run_output):
        raise RuntimeError("slack is down")

    recorder = Recorder()
    agent = make_agent("done", notify=[broken, recorder])
    run(agent, mode)
    assert recorder.seen == [(RunStatus.completed, RunStatus.completed)]
    assert agent.get_last_run_output(session_id="s").content == "done"


@pytest.mark.parametrize("mode", MODES)
def test_notifier_that_skips_super_init_uses_the_default_outcomes(mode):
    class Webhook(Notifier):
        def __init__(self, url):
            self.url = url
            self.seen = []

        def notify(self, run_output, agent):
            self.seen.append(run_output.status)

    webhook = Webhook("https://example.com")
    run(make_agent("done", notify=webhook), mode)
    assert webhook.seen == [RunStatus.completed]


def test_functions_get_the_arguments_they_name():
    seen = {}

    async def notify(run_output, agent, run_context, user_id, metadata):
        seen.update(content=run_output.content, agent=agent.name, user_id=user_id, metadata=metadata)

    asyncio.run(make_agent("done", notify=notify).arun("hi", user_id="u", metadata={"email": "a@b.c"}))
    assert seen == {"content": "done", "agent": "Bot", "user_id": "u", "metadata": {"email": "a@b.c"}}


class AsyncNotifier(Notifier):
    def __init__(self):
        super().__init__()
        self.seen = []

    async def notify(self, run_output, agent):
        self.seen.append(run_output.status)


def test_async_notifiers_are_skipped_with_a_warning_in_a_sync_run(monkeypatch):
    warnings, seen = [], []
    monkeypatch.setattr("agno.agent._notify.log_warning", warnings.append)

    async def notify(run_output):
        seen.append(run_output)

    async_notifier = AsyncNotifier()
    agent = make_agent("done", notify=[notify, lambda run_output: notify(run_output), async_notifier])
    assert agent.run("hi").status == RunStatus.completed
    assert seen == async_notifier.seen == []
    assert len(warnings) == 3 and all("Use arun()" in warning for warning in warnings)


@pytest.mark.parametrize("mode", ["async", "async_stream"])
def test_notifier_may_define_notify_as_async(mode):
    notifier = AsyncNotifier()
    run(make_agent("done", notify=notifier), mode)
    assert notifier.seen == [RunStatus.completed]


async def test_notification_survives_a_disconnect_while_it_is_sent():
    started, sent = asyncio.Event(), asyncio.Event()

    async def notify(run_output: RunOutput):
        started.set()
        await asyncio.sleep(0.05)
        sent.set()

    agent = make_agent("done", notify=notify)
    task = asyncio.create_task(agent.arun("hi", session_id="s"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.wait_for(sent.wait(), 1)
    assert agent.get_last_run_output(session_id="s").status == RunStatus.completed


@pytest.mark.parametrize("worker_managed", [False, True])
async def test_interrupted_run_notifies_cancelled_unless_a_worker_owns_its_end(worker_managed, monkeypatch):
    monkeypatch.setattr("agno.run.concurrency.is_worker_managed", lambda run_id: worker_managed)
    started = asyncio.Event()

    async def hang(run_input):
        started.set()
        await asyncio.sleep(10)

    recorder = Recorder(on=ALL)
    task = asyncio.create_task(make_agent("done", pre_hooks=[hang], notify=recorder).arun("hi", session_id="s"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await await_background_runs()
    assert recorder.seen == ([] if worker_managed else [(RunStatus.cancelled, RunStatus.cancelled)])


def slow_store(monkeypatch) -> asyncio.Event:
    """Make every terminal write take a while. The event says that one is under way."""
    persist, writing = _run.apersist_run_in_session, asyncio.Event()

    async def slow_persist(*args, **kwargs):
        writing.set()
        await asyncio.sleep(0.05)
        return await persist(*args, **kwargs)

    monkeypatch.setattr(_run, "apersist_run_in_session", slow_persist)
    return writing


def break_store(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise RuntimeError("db down")

    async def afail(*args, **kwargs):
        fail()

    monkeypatch.setattr(_run, "persist_run_in_session", fail)
    monkeypatch.setattr(_run, "apersist_run_in_session", afail)


async def test_interrupted_run_notifies_after_a_slow_store(monkeypatch):
    slow_store(monkeypatch)
    started = asyncio.Event()

    async def hang(run_input):
        started.set()
        await asyncio.sleep(10)

    recorder = Recorder(on=ALL)
    task = asyncio.create_task(make_agent("done", pre_hooks=[hang], notify=recorder).arun("hi", session_id="s"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await await_background_runs()
    assert recorder.seen == [(RunStatus.cancelled, RunStatus.cancelled)]


@pytest.mark.parametrize("worker_managed", [False, True])
@pytest.mark.parametrize("stream", [False, True])
async def test_run_interrupted_while_it_is_stored_notifies_once(stream, worker_managed, monkeypatch):
    monkeypatch.setattr("agno.run.concurrency.is_worker_managed", lambda run_id: worker_managed)
    writing = slow_store(monkeypatch)
    recorder = Recorder(on=ALL)
    agent = make_agent("done", notify=recorder)

    async def consume():
        if stream:
            async for _ in agent.arun("hi", session_id="s", stream=True, stream_events=True):
                pass
        else:
            await agent.arun("hi", session_id="s")

    task = asyncio.create_task(consume())
    await writing.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await await_background_runs()
    assert recorder.seen == ([] if worker_managed else [(RunStatus.cancelled, RunStatus.cancelled)])


async def test_background_run_notifies_once():
    done = asyncio.Event()
    seen = []

    async def notify(run_output):
        seen.append(run_output.status)
        done.set()

    await make_agent("done", notify=notify).arun("hi", session_id="s", background=True)
    await asyncio.wait_for(done.wait(), 2)
    await await_background_runs()
    assert seen == [RunStatus.completed]


class Urgent(BaseModel):
    """Triage."""

    urgent: bool = Field(description="Needs action today")


def make_decision_agent(error=None, **kwargs) -> Agent:
    class FakeDecisionModel(DecisionModel):
        def _request(self, body):
            if error is not None:
                raise error
            return {"model": "fake", "answers": {"urgent": {"type": "noul", "noul": 0.9}}}

        async def _arequest(self, body):
            return self._request(body)

    model = FakeDecisionModel(id="fake", name="fake", provider="fake")
    return Agent(model=model, output_schema=Urgent, db=InMemoryDb(), telemetry=False, **kwargs)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("error, status", [(None, RunStatus.completed), (RuntimeError("boom"), RunStatus.error)])
def test_decision_models_notify_too(mode, error, status):
    recorder = Recorder()
    run(make_decision_agent(error, notify=recorder), mode)
    assert recorder.seen == [(status, status)]


@pytest.mark.parametrize("mode", MODES)
def test_decision_that_cannot_be_stored_is_still_told(mode, monkeypatch):
    break_store(monkeypatch)
    seen = []
    with pytest.raises(RuntimeError):
        run(make_decision_agent(notify=lambda run_output: seen.append(run_output.status)), mode)
    assert seen == [RunStatus.error]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_a_notifier_that_edits_the_output_does_not_change_the_run(mode):
    def shorten(run_output):
        run_output.content = "short"

    agent = make_agent("done", notify=shorten)
    result = agent.run("hi") if mode == "sync" else asyncio.run(agent.arun("hi"))
    assert result.content == "done"


def test_notifiers_may_be_given_as_a_tuple():
    first, second = Recorder(), Recorder()
    run(make_agent("done", notify=(first, second)), "sync")
    assert len(first.seen) == len(second.seen) == 1


def test_copies_share_the_notifier():
    recorder = Recorder()
    assert make_agent("done", notify=recorder).deep_copy().notify is recorder


def test_a_copy_can_change_its_own_list_of_notifiers():
    recorder = Recorder()
    agent = make_agent("done", notify=[recorder])
    agent.deep_copy().notify.append(print)
    assert agent.notify == [recorder]


@pytest.mark.parametrize("on, wanted", [(None, True), ("completed", True), (["error"], False)])
@pytest.mark.parametrize("mode", MODES)
def test_outcomes_set_on_a_notifier_directly(mode, on, wanted):
    class Direct(Recorder):
        def __init__(self):
            self.on = on
            self.seen = []

    direct = Direct()
    agent = make_agent("done", notify=direct)
    run(agent, mode)
    assert [status for status, _ in direct.seen] == ([RunStatus.completed] if wanted else [])


def test_outcomes_set_on_a_notifier_class():
    class Errors(Recorder):
        on = ["error"]

    assert Errors().on == {"error"} and Errors(on=["paused"]).on == {"paused"}


def test_functions_do_not_hear_about_cancelled_runs():
    seen = []
    run(make_agent(RunCancelledException("stop"), notify=lambda run_output: seen.append(run_output)), "sync")
    assert seen == []


@pytest.mark.parametrize("mode", MODES)
def test_a_cancelled_error_from_a_notifier_stays_with_the_notifier(mode):
    def broken(run_output):
        raise asyncio.CancelledError()

    recorder = Recorder()
    agent = make_agent("done", notify=[broken, recorder])
    run(agent, mode)
    assert recorder.seen == [(RunStatus.completed, RunStatus.completed)]


async def test_sync_notifiers_do_not_run_on_the_event_loop():
    threads = []

    class Where(Notifier):
        def notify(self, run_output, agent):
            threads.append(threading.get_ident())

    await make_agent("done", notify=[Where(), lambda run_output: threads.append(threading.get_ident())]).arun("hi")
    assert len(threads) == 2 and threading.get_ident() not in threads


@pytest.mark.parametrize("end", ["reject", "cancel"])
@pytest.mark.parametrize("mode", MODES)
def test_resume_that_is_rejected_or_cancelled_notifies(mode, end):
    def reject(run_output):
        raise OutputCheckError("no", check_trigger=CheckTrigger.OUTPUT_NOT_ALLOWED)

    recorder = Recorder(on=ALL)
    step = RunCancelledException("stop") if end == "cancel" else "done"
    agent = make_agent(DEPLOY_CALL, step, tools=[deploy], notify=recorder)
    run(agent, mode)
    agent.post_hooks = [reject]
    resume(agent, mode)
    status = RunStatus.cancelled if end == "cancel" else RunStatus.error
    assert recorder.seen == [(RunStatus.paused, RunStatus.paused), (status, status)]


def test_pause_is_told_before_a_stream_shows_it():
    recorder = Recorder()
    agent = make_agent(DEPLOY_CALL, "done", tools=[deploy], notify=recorder)
    for event in agent.run("hi", session_id="s", stream=True, stream_events=True):
        if event.is_paused:
            assert recorder.seen == [(RunStatus.paused, RunStatus.paused)]
            resume(agent, "sync")
    assert [status for status, _ in recorder.seen] == [RunStatus.paused, RunStatus.completed]


async def test_pause_is_told_even_if_the_consumer_blocks_the_loop():
    told, seen = threading.Event(), []

    def notify(run_output):
        seen.append(RunStatus(run_output.status))
        told.set()

    agent = make_agent(DEPLOY_CALL, "done", tools=[deploy], notify=notify)
    async for event in agent.arun("hi", session_id="s", stream=True, stream_events=True):
        if event.is_paused:
            # As a console prompt does
            assert told.wait(5)
            for requirement in event.requirements:
                requirement.confirm()
            await agent.acontinue_run(run_id=event.run_id, requirements=event.requirements, session_id="s")
    assert seen == [RunStatus.paused, RunStatus.completed]


@pytest.mark.parametrize("last", ["RunPaused", "RunCompleted"])
@pytest.mark.parametrize("mode", ["sync", "async"])
async def test_leaving_a_stream_at_its_last_event_notifies_once(mode, last):
    recorder = Recorder(on=ALL)
    steps = ["done"] if last == "RunCompleted" else [DEPLOY_CALL]
    agent = make_agent(*steps, tools=[deploy], notify=recorder)
    if mode == "sync":
        stream = agent.run("hi", session_id="s", stream=True, stream_events=True)
        next(event for event in stream if event.event == last)
        stream.close()
    else:
        stream = agent.arun("hi", session_id="s", stream=True, stream_events=True)
        async for event in stream:
            if event.event == last:
                break
        await stream.aclose()
        await await_background_runs()
    assert [status for status, _ in recorder.seen] == [RunStatus[last[3:].lower()]]


async def test_agents_given_the_same_run_context_keep_their_notifications_apart(monkeypatch):
    cleanup = _run.acleanup_run

    async def slow_cleanup(run_id):
        await asyncio.sleep(0.02)
        await cleanup(run_id)

    monkeypatch.setattr(_run, "acleanup_run", slow_cleanup)
    seen = []
    context = RunContext(run_id="r", session_id="s")
    agents = [
        make_agent(name, notify=lambda run_output, name=name: seen.append((name, run_output.content)))
        for name in ("a", "b")
    ]
    await asyncio.gather(*(agent.arun("hi", run_context=context) for agent in agents))
    assert sorted(seen) == [("a", "a"), ("b", "b")]


@pytest.mark.parametrize("not_waiting", ["slow", "worker", "hooks_in_background"])
async def test_async_run_does_not_wait_forever(not_waiting, monkeypatch):
    release, sent = asyncio.Event(), []

    async def notify(run_output):
        await release.wait()
        sent.append(run_output.status)

    agent = make_agent("done", notify=notify)
    if not_waiting == "slow":
        monkeypatch.setattr("agno.agent._notify.NOTIFY_WAIT_SECONDS", 0.01)
    elif not_waiting == "worker":
        monkeypatch.setattr("agno.agent._notify.is_worker_managed", lambda run_id: True)
    else:
        agent._run_hooks_in_background = True
    assert (await agent.arun("hi", session_id="s")).status == RunStatus.completed
    assert sent == []
    release.set()
    await await_background_runs()
    assert sent == [RunStatus.completed]


@pytest.mark.parametrize("mode", ["async", "async_stream"])
def test_async_run_waits_for_a_slow_notifier(mode):
    sent = []

    async def notify(run_output):
        await asyncio.sleep(0.2)
        sent.append(run_output.status)

    run(make_agent("done", notify=notify), mode)
    assert sent == [RunStatus.completed]


def test_interrupting_a_notification_leaves_the_stored_run_alone():
    def interrupt(run_output):
        raise KeyboardInterrupt()

    agent = make_agent("done", notify=interrupt)
    with pytest.raises(KeyboardInterrupt):
        agent.run("hi", session_id="s")
    assert agent.get_last_run_output(session_id="s").status == RunStatus.completed


@pytest.mark.parametrize("mode", MODES)
def test_failure_that_cannot_be_stored_is_still_told(mode, monkeypatch):
    break_store(monkeypatch)
    seen = []
    with pytest.raises(RuntimeError):
        run(make_agent("done", notify=lambda run_output: seen.append(run_output.status)), mode)
    assert seen == [RunStatus.error]


@pytest.mark.parametrize("mode", MODES)
def test_failed_resume_that_cannot_be_stored_is_still_told(mode, monkeypatch):
    seen = []
    agent = make_agent(
        DEPLOY_CALL, "done", tools=[deploy], notify=lambda run_output: seen.append(RunStatus(run_output.status))
    )
    run(agent, mode)
    break_store(monkeypatch)
    with pytest.raises(RuntimeError):
        resume(agent, mode)
    assert seen == [RunStatus.paused, RunStatus.error]


async def test_background_failure_that_cannot_be_stored_notifies_once(monkeypatch):
    break_store(monkeypatch)
    seen = []
    agent = make_agent("done", notify=lambda run_output: seen.append(run_output.status))
    await agent.arun("hi", session_id="s", background=True)
    await await_background_runs()
    assert seen == [RunStatus.error]


@pytest.mark.parametrize("inside_the_stream", [False, True])
async def test_resume_with_the_same_run_context_notifies_again(inside_the_stream):
    recorder = Recorder()
    agent = make_agent(DEPLOY_CALL, "done", tools=[deploy], notify=recorder)
    context = RunContext(run_id="r", session_id="s")

    async def go_on(paused):
        for requirement in paused.requirements:
            requirement.confirm()
        await agent.acontinue_run(
            run_id=paused.run_id, requirements=paused.requirements, session_id="s", run_context=context
        )

    paused = None
    async for event in agent.arun("hi", session_id="s", run_context=context, stream=True, stream_events=True):
        if event.is_paused:
            paused = event
            if inside_the_stream:
                await go_on(paused)
    if not inside_the_stream:
        await go_on(paused)
    assert [status for status, _ in recorder.seen] == [RunStatus.paused, RunStatus.completed]


def test_resume_with_the_same_run_context_can_still_be_told_as_cancelled():
    recorder = Recorder(on=ALL)
    agent = make_agent(DEPLOY_CALL, RunCancelledException("stop"), tools=[deploy], notify=recorder)
    context = RunContext(run_id="r", session_id="s")
    paused = agent.run("hi", session_id="s", run_context=context)
    for requirement in paused.requirements:
        requirement.confirm()
    agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s", run_context=context)
    assert [status for status, _ in recorder.seen] == [RunStatus.paused, RunStatus.cancelled]


def test_interrupting_a_stream_after_its_end_was_told_does_not_notify_again():
    recorder = Recorder(on=ALL)
    stream = make_agent("done", notify=recorder).run("hi", session_id="s", stream=True, stream_events=True)
    next(event for event in stream if event.event == "RunCompleted")
    stream.throw(KeyboardInterrupt())
    stream.close()
    assert [status for status, _ in recorder.seen] == [RunStatus.completed]


def test_a_run_context_can_be_copied_while_a_notification_is_sent():
    copies = []

    async def main():
        context = RunContext(run_id="r", session_id="s")

        async def notify(run_output):
            copies.append(deepcopy(context))

        await make_agent("done", notify=notify).arun("hi", run_context=context)

    asyncio.run(main())
    assert len(copies) == 1


@pytest.mark.parametrize("stream", [False, True])
async def test_background_run_that_never_starts_notifies(stream, monkeypatch):
    persist, calls = _run.apersist_run_transition, []

    async def fail_once(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError("db down")
        return await persist(*args, **kwargs)

    monkeypatch.setattr(_run, "apersist_run_transition", fail_once)
    recorder = Recorder()
    agent = make_agent("done", notify=recorder)
    result = agent.arun("hi", session_id="s", background=True, stream=stream)
    if stream:
        async for _ in result:
            pass
    else:
        await result
    await await_background_runs()
    assert recorder.seen == [(RunStatus.error, RunStatus.error)]


async def test_background_run_that_fails_after_its_end_was_told_notifies_once(monkeypatch):
    async def fail(run_id):
        raise RuntimeError("cleanup failed")

    recorder = Recorder()
    agent = make_agent("done", notify=recorder)
    with monkeypatch.context() as patched:
        patched.setattr(_run, "acleanup_run", fail)
        await agent.arun("hi", session_id="s", background=True)
        await await_background_runs()
    assert [status for status, _ in recorder.seen] == [RunStatus.completed]


async def test_background_run_does_not_wait_for_its_notifier(monkeypatch):
    monkeypatch.setattr("agno.agent._notify.NOTIFY_WAIT_SECONDS", 60)
    release, seen = asyncio.Event(), []

    async def notify(run_output):
        await release.wait()
        seen.append(run_output.status)

    async def consume():
        async for _ in make_agent("done", notify=notify).arun("hi", session_id="s", background=True, stream=True):
            pass

    await asyncio.wait_for(consume(), 5)
    assert seen == []
    release.set()
    await await_background_runs()
    assert seen == [RunStatus.completed]


async def test_success_that_was_not_stored_is_not_told_when_its_retry_is_cancelled(monkeypatch):
    break_store(monkeypatch)
    seen, retrying = [], asyncio.Event()
    monkeypatch.setattr(_run, "log_warning", lambda message: retrying.set() if "Retrying" in message else None)
    agent = make_agent("done", retries=1, delay_between_retries=30, notify=lambda run_output: seen.append(run_output))
    task = asyncio.create_task(agent.arun("hi", session_id="s"))
    await retrying.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await await_background_runs()
    assert seen == []


def test_leaving_the_loop_stops_a_notification_instead_of_starting_the_next():
    seen = []

    async def hang(run_output):
        await asyncio.sleep(30)

    async def main():
        agent = make_agent("done", notify=[hang, lambda run_output: seen.append(run_output)])
        agent._run_hooks_in_background = True
        await agent.arun("hi", session_id="s")
        await asyncio.sleep(0)

    asyncio.run(main())
    if sys.version_info >= (3, 11):
        assert seen == []


async def test_streamed_background_resume_that_fails_validation_notifies():
    recorder = Recorder()
    agent = make_agent(DEPLOY_CALL, ValueError("bad"), tools=[deploy], notify=recorder)
    paused = await agent.arun("hi", session_id="s")
    for requirement in paused.requirements:
        requirement.confirm()
    async for _ in agent.acontinue_run(
        run_id=paused.run_id, requirements=paused.requirements, session_id="s", background=True, stream=True
    ):
        pass
    await await_background_runs()
    assert recorder.seen == [(RunStatus.paused, RunStatus.paused), (RunStatus.error, RunStatus.error)]
