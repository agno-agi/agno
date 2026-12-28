"""Git Source validation on all Company SQL adapters."""

import pytest

from agno.company.execution import _call
from tests.integration.db.test_company_execution_parity import accepted, system  # noqa: F401, F811

URL = "https://github.com/octocat/Hello-World"
PIN = {"url": URL, "branch": "master", "commit": "a" * 40}


@pytest.mark.asyncio
async def test_git_source_partial_updates_validate_complete_reference(system):  # noqa: F811
    client, db, _, _, _ = system
    task = await accepted(client)
    await _call(
        db,
        "create_source",
        {"id": "source", "goal_id": task["goal_id"], "type": "git", "reference": URL, "created_at": 1},
    )
    updated = await _call(db, "update_source", "source", config={"branch": "main"})
    assert updated["config"] == {"branch": "main"}
    for fields in ({"reference": "https://gitlab.com/a/b"}, {"config": {"branch": "--bad"}}):
        with pytest.raises(ValueError):
            await _call(db, "update_source", "source", **fields)
        assert await _call(db, "get_source", "source") == updated


@pytest.mark.asyncio
async def test_legacy_git_source_can_be_updated_without_replacing_reference(system):  # noqa: F811
    client, db, _, _, _ = system
    task = await accepted(client)
    source = await _call(
        db,
        "create_source",
        {
            "id": "legacy",
            "goal_id": task["goal_id"],
            "type": "git",
            "reference": "https://gitlab.com/a/b",
            "created_at": 1,
        },
    )
    updated = await _call(db, "update_source", source["id"], credential_ref="READ_TOKEN", config={"branch": "main"})
    assert updated["reference"] == source["reference"]
    assert updated["credential_ref"] == "READ_TOKEN"
    with pytest.raises(ValueError):
        await _call(db, "update_source", source["id"], reference="https://gitlab.com/a/c")
    with pytest.raises(ValueError):
        await _call(db, "update_source", source["id"], config={"branch": "--invalid"})
    assert await _call(db, "get_source", source["id"]) == updated
