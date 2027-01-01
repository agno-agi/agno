import json

from sqlalchemy import Column, MetaData, String, Table, create_engine, select
from sqlalchemy.orm import sessionmaker

from agno.vectordb.singlestore.singlestore import SingleStore


def _make_db():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    table = Table("docs", metadata, Column("id", String), Column("meta_data", String))
    metadata.create_all(engine)

    db = object.__new__(SingleStore)
    db.table = table
    db.Session = sessionmaker(bind=engine)
    return db, table


def test_delete_by_metadata_matches_subset_and_key_order():
    db, table = _make_db()
    with db.Session.begin() as session:
        session.execute(
            table.insert(),
            [
                {"id": "a", "meta_data": json.dumps({"tenant": "acme", "source": "x"})},
                {"id": "b", "meta_data": json.dumps({"tenant": "acme"})},
                {"id": "c", "meta_data": json.dumps({"source": "y", "tenant": "acme"})},
                {"id": "d", "meta_data": json.dumps({"tenant": "other", "source": "x"})},
                {"id": "e", "meta_data": None},
            ],
        )

    assert db.delete_by_metadata({"tenant": "acme"}) is True
    with db.Session() as session:
        remaining = [row.id for row in session.execute(select(table))]
    assert remaining == ["d", "e"]


def test_delete_by_metadata_multi_key_ignores_serialization_key_order():
    db, table = _make_db()
    with db.Session.begin() as session:
        session.execute(
            table.insert(),
            [
                {"id": "a", "meta_data": '{"z": 1, "a": 2, "extra": true}'},
                {"id": "b", "meta_data": '{"z": 1, "a": 3}'},
            ],
        )

    assert db.delete_by_metadata({"a": 2, "z": 1}) is True
    with db.Session() as session:
        remaining = [row.id for row in session.execute(select(table))]
    assert remaining == ["b"]


def test_delete_by_metadata_empty_filter_deletes_nothing():
    db, table = _make_db()
    with db.Session.begin() as session:
        session.execute(
            table.insert(),
            [{"id": "a", "meta_data": json.dumps({"tenant": "acme"})}],
        )

    assert db.delete_by_metadata({}) is False
    with db.Session() as session:
        remaining = [row.id for row in session.execute(select(table))]
    assert remaining == ["a"]
