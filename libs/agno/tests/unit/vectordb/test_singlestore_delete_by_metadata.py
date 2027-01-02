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


def test_delete_by_metadata_distinguishes_bool_from_int():
    db, table = _make_db()
    with db.Session.begin() as session:
        session.execute(
            table.insert(),
            [
                {"id": "int_one", "meta_data": json.dumps({"count": 1})},
                {"id": "bool_true", "meta_data": json.dumps({"count": True})},
                {"id": "int_zero", "meta_data": json.dumps({"count": 0})},
                {"id": "bool_false", "meta_data": json.dumps({"count": False})},
                {"id": "nested_bool", "meta_data": json.dumps({"nested": {"flag": True}})},
                {"id": "nested_int", "meta_data": json.dumps({"nested": {"flag": 1}})},
            ],
        )

    assert db.delete_by_metadata({"count": 1}) is True
    with db.Session() as session:
        remaining = [row.id for row in session.execute(select(table))]
    assert remaining == ["bool_true", "int_zero", "bool_false", "nested_bool", "nested_int"]

    assert db.delete_by_metadata({"count": False}) is True
    with db.Session() as session:
        remaining = [row.id for row in session.execute(select(table))]
    assert remaining == ["bool_true", "int_zero", "nested_bool", "nested_int"]

    assert db.delete_by_metadata({"nested": {"flag": True}}) is True
    with db.Session() as session:
        remaining = [row.id for row in session.execute(select(table))]
    assert remaining == ["bool_true", "int_zero", "nested_int"]


def test_delete_by_metadata_streams_rows_with_yield_per():
    db, table = _make_db()
    with db.Session.begin() as session:
        session.execute(
            table.insert(),
            [{"id": "a", "meta_data": json.dumps({"tenant": "acme"})}],
        )

    seen_options = []
    orig_session_cls = db.Session

    class TrackingSession:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            self._ctx = self._inner.__enter__()
            return self

        def __exit__(self, *args):
            return self._inner.__exit__(*args)

        def execute(self, stmt, *args, **kwargs):
            seen_options.append(dict(stmt.get_execution_options()))
            return self._ctx.execute(stmt, *args, **kwargs)

    db.Session = type("Factory", (), {"begin": staticmethod(lambda: TrackingSession(orig_session_cls.begin()))})()

    assert db.delete_by_metadata({"tenant": "acme"}) is True
    assert any(opts.get("yield_per") for opts in seen_options)
