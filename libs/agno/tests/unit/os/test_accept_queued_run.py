"""aaccept_queued_run options a door sets for itself: media for the PENDING run row, and no wake."""

from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.os.job_queue import aaccept_queued_run

MEDIA = [{"kind": "file", "filename": "notes.txt", "content": "bm90ZXM="}]


@pytest.fixture()
def harness(monkeypatch):
    prepared: List[Dict[str, Any]] = []
    wakes: List[int] = []

    async def recording_prepare(component, component_type, run_id, session_id, user_id, input, **kwargs):
        prepared.append({"run_id": run_id, "input": input, **kwargs})

    monkeypatch.setattr("agno.os.job_queue.aprepare_queued_run", recording_prepare)
    worker = SimpleNamespace(store=InMemoryQueueStore(), config=QueueConfig(durable=True), wake=lambda: wakes.append(1))
    return SimpleNamespace(worker=worker, prepared=prepared, wakes=wakes)


async def _accept(harness, run_id: str, **options) -> Dict[str, Any]:
    return await aaccept_queued_run(
        harness.worker,
        SimpleNamespace(id="a1"),
        "agent",
        "a1",
        run_id=run_id,
        session_id="s1",
        user_id=None,
        payload={"input": "hi", "kwargs": {}},
        **options,
    )


@pytest.mark.asyncio
async def test_media_reaches_the_pending_run_row(harness):
    result = await _accept(harness, "r1", media=MEDIA)
    assert result["accepted"] is True
    assert harness.prepared == [{"run_id": "r1", "input": "hi", "media": MEDIA}]


@pytest.mark.asyncio
async def test_no_media_is_not_passed_to_the_prepare(harness):
    await _accept(harness, "r1")
    assert harness.prepared == [{"run_id": "r1", "input": "hi"}]


@pytest.mark.asyncio
async def test_wake_false_leaves_the_ticket_to_the_poll(harness):
    result = await _accept(harness, "r1", wake=False)
    assert result["accepted"] is True and len(harness.prepared) == 1
    assert harness.wakes == []
    await _accept(harness, "r2")
    assert harness.wakes == [1]
