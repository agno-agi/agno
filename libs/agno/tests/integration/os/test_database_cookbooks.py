"""Exercise the AgentOS database examples with temporary SQLite and local media."""

import runpy
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/02_databases"


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")


def test_agent_inherits_local_database():
    with TestClient(runpy.run_path(str(EXAMPLES / "basic.py"))["app"]()) as client:
        config = client.get("/config").json()
        assert config["os_database"] == config["agents"][0]["db_id"] == "agent-os-default-db"
        assert Path("tmp/databases.db").is_file()


@pytest.mark.parametrize("delete_media", [False, True])
def test_local_session_media(monkeypatch, delete_media):
    from agno.models.message import MessageMetrics
    from agno.models.openai import OpenAIResponses
    from agno.models.response import ModelResponse

    async def answer(*args, **kwargs):
        return ModelResponse(role="assistant", content="Five.", response_usage=MessageMetrics())

    monkeypatch.setattr(OpenAIResponses, "ainvoke", answer)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("AGNO_FILE_OUTPUT_S3_BUCKET", "unused")
    monkeypatch.setitem(sys.modules, "agno.media.storage.s3", None)
    app = runpy.run_path(str(EXAMPLES / "media_storage_delete.py"))["app"]
    data = b"color,seats\nblue,5\n"
    with TestClient(app()) as client:
        response = client.post(
            "/agents/media-delete-agent/runs",
            data={"session_id": "seats", "message": "How many seats?", "stream": "false"},
            files={"files": ("seats.csv", data, "text/csv")},
        )
        assert response.status_code == 200
        assert response.json()["content"] == "Five."
        session = client.get("/sessions/seats").json()
        key = next(
            file["media_reference"]["storage_key"]
            for message in session["chat_history"]
            for file in message.get("files") or []
        )
        stored = Path("tmp/session_media") / key
        assert stored.read_bytes() == data
        route = f"/sessions/seats/media/{key}"
        assert client.get(route).content == data
        query = "?delete_media=true" if delete_media else ""
        assert client.delete(f"/sessions/seats{query}").status_code == 204
        assert stored.exists() == (not delete_media)
        assert client.get(route).status_code == 404


@pytest.mark.parametrize(
    "script, backend, options",
    [
        ("s3_media_storage", "s3", {}),
        ("gcs_media_storage", "gcs", {}),
        ("media_storage_delete", "s3", {"use_s3": True}),
    ],
)
def test_cloud_storage_requires_a_bucket_before_loading_sdk(monkeypatch, script, backend, options):
    key = f"AGNO_FILE_OUTPUT_{backend.upper()}_BUCKET"
    monkeypatch.setenv(key, "  ")
    monkeypatch.setitem(sys.modules, f"agno.media.storage.{backend}", None)
    with pytest.raises(ValueError, match=key):
        runpy.run_path(str(EXAMPLES / f"{script}.py"))["app"](**options)
