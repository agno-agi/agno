"""A Goal's objective is compared and written in one transaction, on SQLite and PostgreSQL, sync and async."""

import asyncio
import threading

import pytest

from agno.company import AsyncCompanyManager, CompanyManager
from agno.db.base import AsyncBaseDb
from agno.db.schemas.goals import ObjectiveChanged
from tests.integration.db.test_company_playbook_parity import call
from tests.integration.db.test_company_playbook_parity import db as company_db

db = company_db


def _manager(db):
    return AsyncCompanyManager(db) if isinstance(db, AsyncBaseDb) else CompanyManager(db)


async def _at_once(manager, goal_id, original, edits):
    """Send every edit against the same objective at the same moment. Each gives the Goal or the refusal."""
    if isinstance(manager, AsyncCompanyManager):
        changes = (manager.update(goal_id, expected_objective=original, objective=edit) for edit in edits)
        return await asyncio.gather(*changes, return_exceptions=True)
    start = threading.Barrier(len(edits))

    def change(edit):
        start.wait()
        try:
            return manager.update(goal_id, expected_objective=original, objective=edit)
        except ObjectiveChanged as changed:
            return changed

    return await asyncio.gather(*(asyncio.to_thread(change, edit) for edit in edits))


@pytest.mark.asyncio
@pytest.mark.parametrize("writers", [2, 5])
async def test_changes_against_the_same_objective_at_the_same_moment_save_exactly_one(db, writers):
    manager = _manager(db)
    goal = await call(manager.create, name="SDK", objective="Ship the SDK.", user_id="alice")
    # Repeated: with the comparison outside the write's transaction, two changes both succeeded and
    # one was lost in most runs, not in every one.
    for round in range(10):
        original = f"Ship the SDK, plan {round}."
        await call(manager.update, goal["id"], objective=original)
        edits = [f"{original} Edit {writer}." for writer in range(writers)]

        results = await _at_once(manager, goal["id"], original, edits)

        saved = [result for result in results if isinstance(result, dict)]
        refused = [result for result in results if isinstance(result, ObjectiveChanged)]
        assert len(saved) == 1 and len(refused) == writers - 1, (round, results)
        stored = (await call(manager.get, goal["id"]))["objective"]
        assert stored == saved[0]["objective"] and stored in edits
        # Each refusal carries the objective that was saved, not the one both started from.
        assert {changed.current for changed in refused} == {stored}


@pytest.mark.asyncio
async def test_an_expected_objective_is_compared_without_spacing_and_none_is_no_objective(db):
    manager = _manager(db)
    goal = await call(manager.create, name="SDK", user_id="alice")
    gid = goal["id"]
    # A Goal with no objective is expected as None or as empty text.
    assert (await call(manager.update, gid, expected_objective=None, objective="Ship the SDK.\n"))["objective"]
    with pytest.raises(ObjectiveChanged) as changed:
        await call(manager.update, gid, expected_objective="", objective="Lost")
    assert changed.value.current == "Ship the SDK.\n"
    assert (await call(manager.update, gid, expected_objective="Ship  the SDK.", objective="Ship weekly."))[
        "objective"
    ] == "Ship weekly."
    # A refused change writes nothing else either, and a name edit with no expectation is unconditional.
    before = await call(manager.get, gid)
    with pytest.raises(ObjectiveChanged):
        await call(manager.update, gid, expected_objective="Ship the SDK.", objective="Lost", name="Renamed")
    assert await call(manager.get, gid) == before
    assert (await call(manager.update, gid, objective="Unconditional."))["objective"] == "Unconditional."
    # A Goal that does not exist is not found, which is not a conflict.
    assert await call(manager.update, "no-such-goal", expected_objective="x", objective="y") is None
