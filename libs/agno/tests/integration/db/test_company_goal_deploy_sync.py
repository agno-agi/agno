"""Deployment and operator edits of the same Goal on persistent SQLite and PostgreSQL."""

import asyncio

import pytest

from agno.company import Goal
from agno.company.bootstrap import arehydrate_goal
from agno.company.execution import _call
from tests.integration.db.test_company_playbook_parity import db as company_db

db = company_db


@pytest.mark.asyncio
async def test_syncs_fields_independently_and_only_from_deployment(db, monkeypatch):
    warnings = []
    monkeypatch.setattr("agno.utils.log.log_warning", warnings.append)
    goal = Goal(id="triage", name="Triage", objective="All issues", sync_on_deploy=True)

    async def deploy(declaration):
        return await arehydrate_goal(db, declaration, trusted=True)

    first = await deploy(goal)
    assert (first["name"], first["objective"], first["updated_at"]) == ("Triage", "All issues", None)
    assert await deploy(goal) == first

    edited = await _call(db, "update_goal", goal.id, objective="Billing issues")
    assert await deploy(goal) == edited
    changed = goal.model_copy(update={"name": "SDK triage", "objective": "SDK issues"})
    assert await arehydrate_goal(db, changed) == edited  # A caller cannot advance the baseline.
    merged = await deploy(changed)
    assert (merged["name"], merged["objective"]) == ("SDK triage", "Billing issues")
    assert len(warnings) == 1 and "triage" in warnings[0] and "objective" in warnings[0]
    assert await deploy(changed) == merged
    assert len(warnings) == 1

    aligned = changed.model_copy(update={"objective": "Billing issues"})
    assert await deploy(aligned) == merged  # Both sides arrived at the same value.
    omitted = Goal(id=goal.id, name=changed.name, sync_on_deploy=True)
    assert await deploy(omitted) == merged
    assert (await deploy(aligned.model_copy(update={"objective": None})))["objective"] is None
    assert (await deploy(aligned))["objective"] == "Billing issues"
    await _call(db, "delete_goal", goal.id)
    archived = await _call(db, "get_goal", goal.id, include_deleted=True)
    assert archived["deleted_at"] is not None
    assert await deploy(goal) == archived


@pytest.mark.asyncio
async def test_deploy_racing_an_operator_edit_keeps_the_edit(db):
    goal = Goal(id="triage", name="Triage", objective="All issues", sync_on_deploy=True)
    await arehydrate_goal(db, goal, trusted=True)
    for index in range(5):
        await _call(db, "update_goal", goal.id, objective=goal.objective)
        goal = goal.model_copy(update={"objective": f"SDK issues {index}"})
        await asyncio.gather(
            arehydrate_goal(db, goal, trusted=True),
            _call(db, "update_goal", goal.id, objective="Billing bugs"),
        )
        assert (await _call(db, "get_goal", goal.id))["objective"] == "Billing bugs"


@pytest.mark.asyncio
async def test_objective_added_after_install_and_yaml_line_endings(db):
    goal = Goal(id="triage", name="Triage", sync_on_deploy=True)
    await arehydrate_goal(db, goal, trusted=True)

    async def deploy(text):
        return await arehydrate_goal(db, goal.model_copy(update={"objective": text}), trusted=True)

    assert (await deploy("Triage bugs\n"))["objective"] == "Triage bugs\n"
    await _call(db, "update_goal", goal.id, objective="Triage bugs")
    assert (await deploy("Triage regressions"))["objective"] == "Triage regressions"

    # First opt-in adopts the explicitly declared objective on an existing installation.
    legacy = Goal(id="legacy", name="Legacy")
    await arehydrate_goal(db, legacy, trusted=True)
    adopted = legacy.model_copy(update={"objective": "Triage bugs", "sync_on_deploy": True})
    assert (await arehydrate_goal(db, adopted, trusted=True))["objective"] == "Triage bugs"
    # Both ways to clear an objective let a later declaration take effect.
    await deploy(None)
    await _call(db, "update_goal", goal.id, objective="")
    assert (await deploy("New objective"))["objective"] == "New objective"
    await deploy("Review:\n- SDK\n- Docs")
    edited = "Review:\n- SDK\n  - Docs"
    await _call(db, "update_goal", goal.id, objective=edited)
    assert (await deploy("Review SDK only"))["objective"] == edited


@pytest.mark.asyncio
async def test_github_case_only_deploy_preserves_source_approval(db):
    from agno.company import AsyncCompanyManager, CompanyManager, Source
    from agno.company.routines import _approve_source_destinations, _open_source_hold
    from agno.db.base import AsyncBaseDb

    source = Source(id="sdk", type="github", reference="Acme/Original")
    goal = Goal(id="triage", name="Triage", sources=[source], sync_on_deploy=True)
    manager = AsyncCompanyManager(db) if isinstance(db, AsyncBaseDb) else CompanyManager(db)

    async def deploy(reference):
        goal.sources = [source.model_copy(update={"reference": reference})]
        await arehydrate_goal(db, goal, trusted=True)
        return await _call(db, "get_source", source.id)

    await deploy(source.reference)
    original = await deploy("Acme/SDK")
    policy = {"goal_id": goal.id, "auto_accept": {"source_ids": [source.id]}}
    await _approve_source_destinations(db, policy)
    old_revision = original["config"]["metadata"]["destination_revision"]
    assert policy["approved_source_destinations"] == {source.id: old_revision}
    renamed = await deploy("acme/sdk")
    assert renamed["reference"] == "acme/sdk"
    assert renamed["config"]["metadata"]["destination_revision"] == old_revision
    assert await _open_source_hold({"goal_id": goal.id}, manager, policy) is None
    assert await deploy("acme/sdk") == renamed
    moved = await deploy("acme/new-sdk")
    assert moved["config"]["metadata"]["destination_revision"] != old_revision
    assert await _open_source_hold({"goal_id": goal.id}, manager, policy)
