import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock


def test_antigravity_download_snapshot_rejects_path_traversal(tmp_path: Path, monkeypatch) -> None:
    """Regression test for #12145: AntigravityTools must confine output_path to cwd."""
    from agno.tools.antigravity import AntigravityTools

    monkeypatch.chdir(tmp_path)
    tools = AntigravityTools(api_key="test-key", base_url="http://127.0.0.1:9")
    res = json.loads(tools.download_antigravity_environment_snapshot(environment_id="env1", output_path="../escape.tar"))
    assert res["status"] == "error"
    assert "outside" in res["message"] or "relative" in res["message"]

    abs_res = json.loads(tools.download_antigravity_environment_snapshot(environment_id="env1", output_path="/tmp/escape.tar"))
    assert abs_res["status"] == "error"
    assert "outside" in abs_res["message"] or "relative" in abs_res["message"]


def test_postgres_export_table_rejects_path_traversal(tmp_path: Path, monkeypatch) -> None:
    """Regression test for #12145: PostgresTools.export_table_to_path must confine path to cwd."""
    fake_psycopg = types.ModuleType("psycopg")
    fake_psycopg.Error = Exception
    fake_psycopg.sql = SimpleNamespace(Identifier=lambda *a: a, SQL=lambda s: SimpleNamespace(format=lambda **kw: s))
    fake_conn_mod = types.ModuleType("psycopg.connection")
    fake_conn_mod.Connection = type("Connection", (), {"__class_getitem__": classmethod(lambda cls, item: cls)})
    fake_rows_mod = types.ModuleType("psycopg.rows")
    fake_rows_mod.DictRow = object
    fake_rows_mod.dict_row = object
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.connection", fake_conn_mod)
    monkeypatch.setitem(sys.modules, "psycopg.rows", fake_rows_mod)
    sys.modules.pop("agno.tools.postgres", None)

    from agno.tools.postgres import PostgresTools

    monkeypatch.chdir(tmp_path)
    pg = PostgresTools(connection=MagicMock())
    res = pg.export_table_to_path(table="users", path="../escape.csv")
    assert res.startswith("Error exporting table:")
    assert not (tmp_path.parent / "escape.csv").exists()


def test_redshift_export_and_quote_ident(tmp_path: Path, monkeypatch) -> None:
    """Regression test for #12145: RedshiftTools must confine export path and escape SQL quotes."""
    fake_rs = types.ModuleType("redshift_connector")
    fake_rs.Error = Exception
    fake_rs.Connection = object
    monkeypatch.setitem(sys.modules, "redshift_connector", fake_rs)
    sys.modules.pop("agno.tools.redshift", None)

    from agno.tools.redshift import RedshiftTools, _quote_ident

    assert _quote_ident('bad"table') == '"bad""table"'

    monkeypatch.chdir(tmp_path)
    rs = RedshiftTools()
    rs._connection = MagicMock()
    res = rs.export_table_to_path(table="events", path="../escape.csv")
    assert res.startswith("Error exporting table:")


def test_e2b_download_methods_reject_path_traversal(tmp_path: Path, monkeypatch) -> None:
    """Regression test for #12145: E2BTools download methods must confine local write paths."""
    fake_e2b = types.ModuleType("e2b_code_interpreter")
    fake_e2b.Sandbox = MagicMock()
    monkeypatch.setitem(sys.modules, "e2b_code_interpreter", fake_e2b)
    sys.modules.pop("agno.tools.e2b", None)

    from agno.tools.e2b import E2BTools

    monkeypatch.chdir(tmp_path)
    e2b = object.__new__(E2BTools)
    e2b.downloaded_files = {}
    e2b.last_execution = SimpleNamespace(
        results=[SimpleNamespace(png="iVBORw0KGgo=", chart={"type": "bar"})]
    )
    e2b.sandbox = MagicMock()

    png_res = e2b.download_png_result(agent=MagicMock(), output_path="../escape.png")
    assert "Invalid output path" in png_res.content

    chart_res = e2b.download_chart_data(agent=MagicMock(), output_path="../escape.json")
    assert "Error extracting chart data" in chart_res.content

    file_res = json.loads(e2b.download_file_from_sandbox(sandbox_path="/tmp/a.txt", local_path="../escape.txt"))
    assert file_res["status"] == "error"
