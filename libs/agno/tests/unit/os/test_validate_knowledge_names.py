"""Collection identity and storage checks shared by AgentOS and knowledge tools."""

from unittest.mock import MagicMock

import pytest

from agno.knowledge import Knowledge
from agno.knowledge.utils import _knowledge_inventory


def _make_knowledge(name, db_id="db1", table_name="knowledge", collection_id=None):
    db = MagicMock(id=db_id, knowledge_table_name=table_name)
    return Knowledge(name=name, db=db, id=collection_id)


class TestValidateKnowledgeInstanceNames:
    def test_unique_names_pass(self):
        collections = [
            _make_knowledge("kb_alpha", "db1"),
            _make_knowledge("kb_beta", "db2"),
            _make_knowledge("kb_gamma", "db3"),
        ]
        assert not _knowledge_inventory(collections)[1]

    @pytest.mark.parametrize("db_id, table", [("db2", "knowledge"), ("db1", "other")])
    def test_same_name_different_catalog_requires_distinct_ids(self, db_id, table):
        collections = [_make_knowledge("shared_name"), _make_knowledge("shared_name", db_id, table)]
        live, conflicts = _knowledge_inventory(collections)
        assert not live and "explicit" in conflicts["shared-name"]
        collections[1] = _make_knowledge("shared_name", db_id, table, collection_id="second")
        assert not _knowledge_inventory(collections)[1]

    def test_duplicate_name_db_table_conflicts(self):
        """Same (name, db_id, table) tuple is ambiguous."""
        collections = [
            _make_knowledge("shared_name", "db1", "knowledge"),
            _make_knowledge("shared_name", "db1", "knowledge"),
        ]
        live, conflicts = _knowledge_inventory(collections)
        assert not live and set(conflicts) == {kb.id for kb in collections}
        assert all("distinct names" in reason for reason in conflicts.values())

    def test_empty_list_passes(self):
        collections = []
        assert not _knowledge_inventory(collections)[1]

    def test_no_contents_db_skipped(self):
        collections = [
            Knowledge(name="orphan"),
            _make_knowledge("valid", "db1"),
        ]
        # The one without contents_db is skipped; no duplicate => passes
        assert not _knowledge_inventory(collections)[1]

    def test_fallback_name_from_db_id(self):
        """When knowledge.name is None, the fallback is 'knowledge_{db.id}'.
        Two with same db_id and same table => duplicate tuple."""
        collections = [
            _make_knowledge(None, "same_db", "knowledge"),
            _make_knowledge(None, "same_db", "knowledge"),
        ]
        live, conflicts = _knowledge_inventory(collections)
        assert not live and set(conflicts) == {kb.id for kb in collections}
        assert all("distinct names" in reason for reason in conflicts.values())

    def test_fallback_name_unique_db_ids(self):
        """Different db.id values produce different fallback names and different tuple keys."""
        collections = [
            _make_knowledge(None, "db_a"),
            _make_knowledge(None, "db_b"),
        ]
        assert not _knowledge_inventory(collections)[1]

    def test_error_message_contains_duplicate_name(self):
        collections = [
            _make_knowledge("dup_name", "db1", "knowledge"),
            _make_knowledge("dup_name", "db1", "knowledge"),
            _make_knowledge("unique", "db3"),
        ]
        live, conflicts = _knowledge_inventory(collections)
        assert list(live) == ["unique"]
        assert "dup_name" in conflicts["dup-name"] and "distinct names" in conflicts["dup-name"]

    def test_multiple_different_duplicates(self):
        collections = [
            _make_knowledge("name_a", "db1", "tbl"),
            _make_knowledge("name_a", "db1", "tbl"),
            _make_knowledge("name_b", "db3", "tbl"),
            _make_knowledge("name_b", "db3", "tbl"),
        ]
        live, conflicts = _knowledge_inventory(collections)
        assert not live and set(conflicts) == {kb.id for kb in collections}
        assert all("distinct names" in reason for reason in conflicts.values())
