"""Check the local trace and exporter configuration without sending data."""

import os
import runpy
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[2] / "24_observability"


def test_trace_order(tmp_path):
    pytest.importorskip("openinference.instrumentation.agno")
    pytest.importorskip("opentelemetry.sdk.trace")
    pytest.importorskip("sqlalchemy")
    # Tracing installs a global provider. Keep it out of the test process.
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "PYTHONPATH": str(ROOT.parents[1] / "libs/agno"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        "AGNO_TELEMETRY": "false",
        "AGNO_TRACK": "false",
    }
    run = subprocess.run(
        [sys.executable, str(ROOT / "00_quickstart/trace_order.py")],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    assert "Order A42 — Shipped on Tuesday" in run.stdout
    assert "3 spans" in run.stdout
    assert (
        run.stdout.index("Order_update.run")
        < run.stdout.index("lookup_order.execute")
        < run.stdout.index("write_update.execute")
    )
    assert not list(tmp_path.rglob("orders.db"))


@pytest.mark.parametrize(
    "example,host",
    [
        ("03_langfuse/langfuse_via_openinference.py", "cloud.langfuse.com"),
        ("03_langfuse/langfuse_structured_output.py", "us.cloud.langfuse.com"),
        ("03_langfuse/langfuse_via_openlit.py", "us.cloud.langfuse.com"),
        ("04_teams/langfuse_team.py", "us.cloud.langfuse.com"),
        ("05_workflows/langfuse_workflow.py", "cloud.langfuse.com"),
    ],
)
def test_langfuse_headers_stay_with_their_collector(example, host, monkeypatch):
    class Configured(Exception):
        pass

    # Stop at exporter construction, before instrumentation or model calls.
    exporter = Mock(side_effect=Configured)
    for module, attributes in {
        "agno.tools.yfinance": ["YFinanceTools"],
        "agno.tools.websearch": ["WebSearchTools"],
        "openinference.instrumentation.agno": ["AgnoInstrumentor"],
        "opentelemetry.sdk.trace": ["TracerProvider"],
        "opentelemetry.sdk.trace.export": ["SimpleSpanProcessor"],
    }.items():
        monkeypatch.setitem(
            sys.modules, module, SimpleNamespace(**dict.fromkeys(attributes))
        )
    monkeypatch.setitem(
        sys.modules,
        "opentelemetry.exporter.otlp.proto.http.trace_exporter",
        SimpleNamespace(OTLPSpanExporter=exporter),
    )
    monkeypatch.setattr(sys, "argv", [example])
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pub")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sec")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://example.invalid")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "other=setting")
    with pytest.raises(Configured):
        runpy.run_path(str(ROOT / example), run_name="__main__")

    exporter.assert_called_once_with(
        endpoint=f"https://{host}/api/public/otel/v1/traces",
        headers={
            "Authorization": "Basic cHViOnNlYw==",
            "x-langfuse-ingestion-version": "4",
        },
    )
    assert os.environ["OTEL_EXPORTER_OTLP_HEADERS"] == "other=setting"


@pytest.mark.parametrize("key", ["PHOENIX_API_KEY", "PHOENIX_CLIENT_HEADERS"])
def test_local_phoenix_refuses_cloud_settings(key, monkeypatch):
    register = Mock()
    monkeypatch.setitem(sys.modules, "phoenix.otel", SimpleNamespace(register=register))
    monkeypatch.setitem(
        sys.modules, "agno.tools.yfinance", SimpleNamespace(YFinanceTools=None)
    )
    monkeypatch.delenv("PHOENIX_API_KEY", raising=False)
    monkeypatch.delenv("PHOENIX_CLIENT_HEADERS", raising=False)
    monkeypatch.setenv(key, "test")
    with pytest.raises(ValueError, match="clean shell"):
        runpy.run_path(
            str(ROOT / "02_openinference/phoenix_local.py"), run_name="__main__"
        )
    register.assert_not_called()
