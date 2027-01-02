from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from agno.db.mongo import AsyncMongoDb, MongoDb
from agno.db.mongo.schemas import get_collection_indexes


@pytest.fixture
def mock_sync_db():
    db = MagicMock()
    db.list_collection_names.return_value = []
    return db


@pytest.fixture
def mock_sync_client(mock_sync_db):
    client = MagicMock()
    client.append_metadata = MagicMock()
    client.__getitem__.return_value = mock_sync_db
    return client


@pytest.fixture
def async_mongo_db():
    return AsyncMongoDb(
        db_url="mongodb://localhost:27017",
        db_name="test_db",
    )


def test_mongo_constructor_maps_scheduler_collections(mock_sync_client):
    db = MongoDb(
        db_client=mock_sync_client,  # type: ignore[arg-type]
        db_name="test_db",
        schedules_collection="custom_schedules",
        schedule_runs_collection="custom_schedule_runs",
    )
    assert db.schedules_table_name == "custom_schedules"
    assert db.schedule_runs_table_name == "custom_schedule_runs"


def test_mongo_get_schedule_run_returns_doc_without_mongo_id(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.find_one.return_value = {"_id": "mongo-id", "id": "run-1", "status": "success"}
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    result = db.get_schedule_run("run-1")

    assert result == {"id": "run-1", "status": "success"}


def test_mongo_get_schedule_run_missing_returns_none(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.find_one.return_value = None
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    assert db.get_schedule_run("missing-run") is None


def test_mongo_get_schedule_returns_doc_without_mongo_id(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.find_one.return_value = {"_id": "mongo-id", "id": "sched-1", "name": "Nightly"}
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    result = db.get_schedule("sched-1")

    assert result == {"id": "sched-1", "name": "Nightly"}


def test_mongo_get_schedule_by_name_returns_doc_without_mongo_id(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.find_one.return_value = {"_id": "mongo-id", "id": "sched-1", "name": "Nightly"}
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    result = db.get_schedule_by_name("Nightly")

    assert result == {"id": "sched-1", "name": "Nightly"}


def test_mongo_get_schedules_returns_paginated_items_and_total(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.count_documents.return_value = 2

    cursor = Mock()
    cursor.sort.return_value = cursor
    cursor.skip.return_value = cursor
    cursor.limit.return_value = [
        {"_id": "mongo-1", "id": "sched-1", "name": "Nightly"},
        {"_id": "mongo-2", "id": "sched-2", "name": "Hourly"},
    ]
    collection.find.return_value = cursor
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    schedules, total = db.get_schedules(enabled=True, limit=10, page=1)

    assert total == 2
    assert schedules == [
        {"id": "sched-1", "name": "Nightly"},
        {"id": "sched-2", "name": "Hourly"},
    ]
    collection.count_documents.assert_called_once_with({"enabled": True})


def test_mongo_get_schedules_default_swallows_error(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.count_documents.side_effect = RuntimeError("forced failure")
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    assert db.get_schedules() == ([], 0)


def test_mongo_get_schedules_raise_on_error_reraises(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.count_documents.side_effect = RuntimeError("forced failure")
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    with pytest.raises(RuntimeError, match="forced failure"):
        db.get_schedules(raise_on_error=True)


def test_mongo_get_schedules_collection_none_raises_under_flag(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    monkeypatch.setattr(db, "_get_collection", lambda table_type: None)

    assert db.get_schedules() == ([], 0)
    with pytest.raises(RuntimeError, match="schedules table unavailable"):
        db.get_schedules(raise_on_error=True)


def test_mongo_create_schedule_inserts_and_returns_data(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    monkeypatch.setattr(
        db,
        "_get_collection",
        lambda table_type, create_collection_if_not_found=True: collection,
    )

    schedule_data = {"id": "sched-1", "name": "Nightly"}
    result = db.create_schedule(schedule_data)

    collection.insert_one.assert_called_once_with(schedule_data)
    assert result == schedule_data


def test_mongo_update_schedule_updates_and_returns_schedule(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    update_result = Mock()
    update_result.matched_count = 1
    collection.update_one.return_value = update_result
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)
    monkeypatch.setattr(db, "get_schedule", lambda schedule_id, user_id=None: {"id": schedule_id, "name": "Updated"})

    result = db.update_schedule("sched-1", name="Updated")

    assert result == {"id": "sched-1", "name": "Updated"}
    assert collection.update_one.call_count == 1


def test_mongo_delete_schedule_cascades_runs(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    schedules_collection = Mock()
    schedule_runs_collection = Mock()
    delete_result = Mock()
    delete_result.deleted_count = 1
    schedules_collection.delete_one.return_value = delete_result

    def _fake_get_collection(table_type):
        if table_type == "schedules":
            return schedules_collection
        if table_type == "schedule_runs":
            return schedule_runs_collection
        return None

    monkeypatch.setattr(db, "_get_collection", _fake_get_collection)

    deleted = db.delete_schedule("sched-1")

    assert deleted is True
    schedule_runs_collection.delete_many.assert_called_once_with({"schedule_id": "sched-1"})
    schedules_collection.delete_one.assert_called_once_with({"id": "sched-1"})


def test_mongo_claim_due_schedule_returns_claimed_schedule(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.find_one_and_update.return_value = {
        "_id": "mongo-id",
        "id": "sched-1",
        "enabled": True,
        "next_run_at": 123,
        "locked_by": "worker-1",
    }
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    result = db.claim_due_schedule("worker-1", lock_grace_seconds=300)

    assert result == {
        "id": "sched-1",
        "enabled": True,
        "next_run_at": 123,
        "locked_by": "worker-1",
    }
    assert collection.find_one_and_update.call_count == 1
    assert "managed_by" not in collection.find_one_and_update.call_args.args[0]
    assert "id" not in collection.find_one_and_update.call_args.args[0]
    db.claim_due_schedule("worker-1", exclude_managed_by="company", exclude_schedule_id="proactive")
    assert collection.find_one_and_update.call_args.args[0]["managed_by"] == {"$ne": "company"}
    assert collection.find_one_and_update.call_args.args[0]["id"] == {"$ne": "proactive"}
    db.claim_due_schedule("worker-1", allowed_endpoints_by_owner={"company": ["/agents/writer/runs"]})
    assert collection.find_one_and_update.call_args.args[0]["$nor"] == [
        {"managed_by": "company", "endpoint": {"$nin": ["/agents/writer/runs"]}}
    ]


def test_mongo_release_schedule_unlocks_and_returns_true(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    update_result = Mock()
    update_result.matched_count = 1
    collection.update_one.return_value = update_result
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    released = db.release_schedule("sched-1", next_run_at=999)

    assert released is True
    assert collection.update_one.call_count == 1


def test_mongo_create_schedule_run_inserts_and_returns_data(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    monkeypatch.setattr(
        db,
        "_get_collection",
        lambda table_type, create_collection_if_not_found=True: collection,
    )

    run_data = {"id": "run-1", "schedule_id": "sched-1", "status": "running"}
    result = db.create_schedule_run(run_data)

    collection.insert_one.assert_called_once_with(run_data)
    assert result == run_data


def test_mongo_update_schedule_run_updates_and_returns_run(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    update_result = Mock()
    update_result.matched_count = 1
    collection.update_one.return_value = update_result
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)
    monkeypatch.setattr(db, "get_schedule_run", lambda run_id, user_id=None: {"id": run_id, "status": "success"})

    result = db.update_schedule_run("run-1", status="success")

    assert result == {"id": "run-1", "status": "success"}
    collection.update_one.assert_called_once()


def test_mongo_get_schedule_runs_returns_paginated_items_and_total(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.count_documents.return_value = 2

    cursor = Mock()
    cursor.sort.return_value = cursor
    cursor.skip.return_value = cursor
    cursor.limit.return_value = [
        {"_id": "mongo-1", "id": "run-1", "schedule_id": "sched-1"},
        {"_id": "mongo-2", "id": "run-2", "schedule_id": "sched-1"},
    ]
    collection.find.return_value = cursor
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    runs, total = db.get_schedule_runs("sched-1", limit=20, page=1)

    assert total == 2
    assert runs == [
        {"id": "run-1", "schedule_id": "sched-1"},
        {"id": "run-2", "schedule_id": "sched-1"},
    ]
    collection.count_documents.assert_called_once_with({"schedule_id": "sched-1"})


def test_mongo_get_collection_supports_scheduler_tables(monkeypatch: pytest.MonkeyPatch, mock_sync_client):
    db = MongoDb(
        db_client=mock_sync_client,  # type: ignore[arg-type]
        db_name="test_db",
        schedules_collection="custom_schedules",
        schedule_runs_collection="custom_schedule_runs",
    )

    calls = []

    def _fake_get_or_create_collection(collection_name: str, collection_type: str, create_collection_if_not_found=True):
        calls.append((collection_name, collection_type, create_collection_if_not_found))
        return Mock()

    monkeypatch.setattr(db, "_get_or_create_collection", _fake_get_or_create_collection)

    schedules_collection = db._get_collection("schedules")
    schedule_runs_collection = db._get_collection("schedule_runs")

    assert schedules_collection is not None
    assert schedule_runs_collection is not None
    assert ("custom_schedules", "schedules", True) in calls
    assert ("custom_schedule_runs", "schedule_runs", True) in calls


def test_mongo_create_all_tables_includes_scheduler_tables(monkeypatch: pytest.MonkeyPatch, mock_sync_client):
    db = MongoDb(
        db_client=mock_sync_client,  # type: ignore[arg-type]
        db_name="test_db",
        schedules_collection="custom_schedules",
        schedule_runs_collection="custom_schedule_runs",
    )

    requested_collections = []
    monkeypatch.setattr(db, "table_exists", lambda table_name: False)

    def _fake_get_collection(table_type: str, create_collection_if_not_found=True):
        requested_collections.append((table_type, create_collection_if_not_found))
        return Mock()

    monkeypatch.setattr(db, "_get_collection", _fake_get_collection)

    db._create_all_tables()

    assert ("schedules", True) in requested_collections
    assert ("schedule_runs", True) in requested_collections


def test_scheduler_index_schemas_registered():
    schedules_indexes = get_collection_indexes("schedules")
    schedule_runs_indexes = get_collection_indexes("schedule_runs")

    assert any(i.get("key") == "id" and i.get("unique") for i in schedules_indexes)
    # ``name`` is indexed but not unique — schedule names are unique per owner, not globally
    assert any(i.get("key") == "name" and not i.get("unique") for i in schedules_indexes)
    assert any(i.get("key") == "user_id" for i in schedules_indexes)
    assert any(i.get("key") == "id" and i.get("unique") for i in schedule_runs_indexes)
    assert any(i.get("key") == "schedule_id" for i in schedule_runs_indexes)
    assert any(i.get("key") == "user_id" for i in schedule_runs_indexes)


def test_async_mongo_constructor_maps_scheduler_collections():
    db = AsyncMongoDb(
        db_url="mongodb://localhost:27017",
        db_name="test_db",
        schedules_collection="custom_schedules",
        schedule_runs_collection="custom_schedule_runs",
    )
    assert db.schedules_table_name == "custom_schedules"
    assert db.schedule_runs_table_name == "custom_schedule_runs"


@pytest.mark.asyncio
async def test_async_mongo_get_schedule_run_returns_doc_without_mongo_id(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    collection.find_one.return_value = {"_id": "mongo-id", "id": "run-1", "status": "success"}
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    result = await db.get_schedule_run("run-1")

    assert result == {"id": "run-1", "status": "success"}


@pytest.mark.asyncio
async def test_async_mongo_get_schedule_run_missing_returns_none(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    collection.find_one.return_value = None
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    assert await db.get_schedule_run("missing-run") is None


@pytest.mark.asyncio
async def test_async_mongo_get_schedule_returns_doc_without_mongo_id(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    collection.find_one.return_value = {"_id": "mongo-id", "id": "sched-1", "name": "Nightly"}
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    result = await db.get_schedule("sched-1")

    assert result == {"id": "sched-1", "name": "Nightly"}


@pytest.mark.asyncio
async def test_async_mongo_get_schedule_by_name_returns_doc_without_mongo_id(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    collection.find_one.return_value = {"_id": "mongo-id", "id": "sched-1", "name": "Nightly"}
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    result = await db.get_schedule_by_name("Nightly")

    assert result == {"id": "sched-1", "name": "Nightly"}


@pytest.mark.asyncio
async def test_async_mongo_get_schedules_returns_paginated_items_and_total(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = MagicMock()
    collection.count_documents = AsyncMock(return_value=2)

    cursor = MagicMock()
    cursor.sort.return_value = cursor
    cursor.skip.return_value = cursor
    cursor.limit.return_value = cursor
    cursor.to_list = AsyncMock(
        return_value=[
            {"_id": "mongo-1", "id": "sched-1", "name": "Nightly"},
            {"_id": "mongo-2", "id": "sched-2", "name": "Hourly"},
        ]
    )
    collection.find.return_value = cursor
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    schedules, total = await db.get_schedules(enabled=True, limit=10, page=1)

    assert total == 2
    assert schedules == [
        {"id": "sched-1", "name": "Nightly"},
        {"id": "sched-2", "name": "Hourly"},
    ]


@pytest.mark.asyncio
async def test_async_mongo_get_schedules_default_swallows_error(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = MagicMock()
    collection.count_documents = AsyncMock(side_effect=RuntimeError("forced failure"))
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    assert await db.get_schedules() == ([], 0)


@pytest.mark.asyncio
async def test_async_mongo_get_schedules_raise_on_error_reraises(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = MagicMock()
    collection.count_documents = AsyncMock(side_effect=RuntimeError("forced failure"))
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    with pytest.raises(RuntimeError, match="forced failure"):
        await db.get_schedules(raise_on_error=True)


@pytest.mark.asyncio
async def test_async_mongo_get_schedules_collection_none_raises_under_flag(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=None))

    assert await db.get_schedules() == ([], 0)
    with pytest.raises(RuntimeError, match="schedules table unavailable"):
        await db.get_schedules(raise_on_error=True)


@pytest.mark.asyncio
async def test_async_mongo_create_schedule_inserts_and_returns_data(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    schedule_data = {"id": "sched-1", "name": "Nightly"}
    result = await db.create_schedule(schedule_data)

    collection.insert_one.assert_called_once_with(schedule_data)
    assert result == schedule_data


@pytest.mark.asyncio
async def test_async_mongo_update_schedule_updates_and_returns_schedule(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    update_result = MagicMock()
    update_result.matched_count = 1
    collection.update_one.return_value = update_result
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))
    monkeypatch.setattr(db, "get_schedule", AsyncMock(return_value={"id": "sched-1", "name": "Updated"}))

    result = await db.update_schedule("sched-1", name="Updated")

    assert result == {"id": "sched-1", "name": "Updated"}
    collection.update_one.assert_called_once()


@pytest.mark.asyncio
async def test_async_mongo_delete_schedule_cascades_runs(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    schedules_collection = AsyncMock()
    schedule_runs_collection = AsyncMock()
    delete_result = MagicMock()
    delete_result.deleted_count = 1
    schedules_collection.delete_one.return_value = delete_result

    async def _fake_get_collection(table_type, create_collection_if_not_found=True):
        if table_type == "schedules":
            return schedules_collection
        if table_type == "schedule_runs":
            return schedule_runs_collection
        return None

    monkeypatch.setattr(db, "_get_collection", _fake_get_collection)

    deleted = await db.delete_schedule("sched-1")

    assert deleted is True
    schedule_runs_collection.delete_many.assert_called_once_with({"schedule_id": "sched-1"})
    schedules_collection.delete_one.assert_called_once_with({"id": "sched-1"})


@pytest.mark.asyncio
async def test_async_mongo_claim_due_schedule_returns_claimed_schedule(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    collection.find_one_and_update.return_value = {
        "_id": "mongo-id",
        "id": "sched-1",
        "enabled": True,
        "next_run_at": 123,
        "locked_by": "worker-1",
    }
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    result = await db.claim_due_schedule("worker-1", lock_grace_seconds=300)

    assert result == {
        "id": "sched-1",
        "enabled": True,
        "next_run_at": 123,
        "locked_by": "worker-1",
    }
    collection.find_one_and_update.assert_called_once()
    assert "managed_by" not in collection.find_one_and_update.call_args.args[0]
    assert "id" not in collection.find_one_and_update.call_args.args[0]
    await db.claim_due_schedule("worker-1", exclude_managed_by="company", exclude_schedule_id="proactive")
    assert collection.find_one_and_update.call_args.args[0]["managed_by"] == {"$ne": "company"}
    assert collection.find_one_and_update.call_args.args[0]["id"] == {"$ne": "proactive"}
    await db.claim_due_schedule("worker-1", allowed_endpoints_by_owner={"company": ["/agents/writer/runs"]})
    assert collection.find_one_and_update.call_args.args[0]["$nor"] == [
        {"managed_by": "company", "endpoint": {"$nin": ["/agents/writer/runs"]}}
    ]


@pytest.mark.asyncio
async def test_async_mongo_release_schedule_unlocks_and_returns_true(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    update_result = MagicMock()
    update_result.matched_count = 1
    collection.update_one.return_value = update_result
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    released = await db.release_schedule("sched-1", next_run_at=999)

    assert released is True
    collection.update_one.assert_called_once()


@pytest.mark.asyncio
async def test_async_mongo_create_schedule_run_inserts_and_returns_data(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    run_data = {"id": "run-1", "schedule_id": "sched-1", "status": "running"}
    result = await db.create_schedule_run(run_data)

    collection.insert_one.assert_called_once_with(run_data)
    assert result == run_data


@pytest.mark.asyncio
async def test_async_mongo_update_schedule_run_updates_and_returns_run(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = AsyncMock()
    update_result = MagicMock()
    update_result.matched_count = 1
    collection.update_one.return_value = update_result
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))
    monkeypatch.setattr(db, "get_schedule_run", AsyncMock(return_value={"id": "run-1", "status": "success"}))

    result = await db.update_schedule_run("run-1", status="success")

    assert result == {"id": "run-1", "status": "success"}
    collection.update_one.assert_called_once()


@pytest.mark.asyncio
async def test_async_mongo_get_schedule_runs_returns_paginated_items_and_total(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = MagicMock()
    collection.count_documents = AsyncMock(return_value=2)

    cursor = MagicMock()
    cursor.sort.return_value = cursor
    cursor.skip.return_value = cursor
    cursor.limit.return_value = cursor
    cursor.to_list = AsyncMock(
        return_value=[
            {"_id": "mongo-1", "id": "run-1", "schedule_id": "sched-1"},
            {"_id": "mongo-2", "id": "run-2", "schedule_id": "sched-1"},
        ]
    )
    collection.find.return_value = cursor
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    runs, total = await db.get_schedule_runs("sched-1", limit=20, page=1)

    assert total == 2
    assert runs == [
        {"id": "run-1", "schedule_id": "sched-1"},
        {"id": "run-2", "schedule_id": "sched-1"},
    ]


# =============================================================================
# Studio 3.0 schedule governance on Mongo
#
# Both primitives used to fall through to BaseDb's NotImplementedError, which
# StudioTools swallows: a Studio schedule on Mongo persisted enabled but without
# managed-target provenance, so archiving its component reported success without
# disabling it and the executor skipped its managed-target validation.
# =============================================================================


def test_mongo_stamp_schedule_provenance_writes_control_plane_columns(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.update_one.return_value = Mock(matched_count=1)
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    assert db.stamp_schedule_provenance("sched-1", managed_by="studio", target_type="agent", target_id="analyst")
    query, update = collection.update_one.call_args[0]
    assert query == {"id": "sched-1"}
    assert update["$set"]["managed_by"] == "studio"
    assert update["$set"]["target_type"] == "agent"
    assert update["$set"]["target_id"] == "analyst"


def test_mongo_stamp_schedule_provenance_refuses_everything_else(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    monkeypatch.setattr(db, "_get_collection", lambda table_type: Mock())

    with pytest.raises(ValueError, match="cannot write"):
        db.stamp_schedule_provenance("sched-1", user_id="mallory")


def test_mongo_stamp_schedule_provenance_missing_row_returns_false(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.update_one.return_value = Mock(matched_count=0)
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    assert db.stamp_schedule_provenance("missing", managed_by="studio") is False


def test_mongo_disable_schedules_for_target_matches_tagged_and_generic_rows(monkeypatch: pytest.MonkeyPatch):
    db = MongoDb(db_client=MagicMock(), db_name="test_db")  # type: ignore[arg-type]
    collection = Mock()
    collection.update_many.return_value = Mock(modified_count=3)
    monkeypatch.setattr(db, "_get_collection", lambda table_type: collection)

    count = db.disable_schedules_for_target("agent", "analyst", reason="target_archived:agent:analyst")

    assert count == 3
    query, update = collection.update_many.call_args[0]
    assert query["enabled"] is True
    # Provenance-tagged rows, plus generic rows by endpoint in both spellings
    # RUN_ENDPOINT_RE accepts.
    assert {"target_type": "agent", "target_id": "analyst"} in query["$or"]
    assert {"endpoint": {"$in": ["/agents/analyst/runs", "/agents/analyst/runs/"]}} in query["$or"]
    # A pipeline update, so updated_at can depend on the stored managed_by.
    (stage,) = update
    assert stage["$set"]["enabled"] is False
    assert stage["$set"]["disabled_reason"] == {"$literal": "target_archived:agent:analyst"}


@pytest.mark.asyncio
async def test_async_mongo_stamp_schedule_provenance_writes_control_plane_columns(
    monkeypatch: pytest.MonkeyPatch,
):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = MagicMock()
    collection.update_one = AsyncMock(return_value=Mock(matched_count=1))
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    assert await db.stamp_schedule_provenance("sched-1", managed_by="studio", target_id="analyst")
    _, update = collection.update_one.call_args[0]
    assert update["$set"]["managed_by"] == "studio"


@pytest.mark.asyncio
async def test_async_mongo_stamp_schedule_provenance_refuses_everything_else(monkeypatch: pytest.MonkeyPatch):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=MagicMock()))

    with pytest.raises(ValueError, match="cannot write"):
        await db.stamp_schedule_provenance("sched-1", enabled=False)


@pytest.mark.asyncio
async def test_async_mongo_disable_schedules_for_target_matches_both_endpoint_spellings(
    monkeypatch: pytest.MonkeyPatch,
):
    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test_db")
    collection = MagicMock()
    collection.update_many = AsyncMock(return_value=Mock(modified_count=2))
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))

    count = await db.disable_schedules_for_target("workflow", "w1", reason="target_archived:workflow:w1")

    assert count == 2
    query, update = collection.update_many.call_args[0]
    assert {"endpoint": {"$in": ["/workflows/w1/runs", "/workflows/w1/runs/"]}} in query["$or"]
    assert update[0]["$set"]["disabled_reason"] == {"$literal": "target_archived:workflow:w1"}
