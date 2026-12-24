"""Exercise the security cookbooks against isolated databases and a local issuer."""

import json
import runpy
import secrets
from contextlib import closing
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from agno.db.sqlite import SqliteDb
from agno.os import create_dev_token
from agno.utils.cryptography import generate_rsa_keys

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/07_security"


@pytest.fixture(autouse=True)
def local_server(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("AGNO_API_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE", "OS_SECURITY_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_bulk_deletion_preserves_shared_content_and_other_users_notes(monkeypatch, tmp_path):
    secret = secrets.token_hex(32)
    monkeypatch.setenv("DEMO_SIGNING_KEY", secret)
    example = runpy.run_path(str(EXAMPLES / "user_isolation_knowledge.py"))

    def headers(user):
        token = create_dev_token(
            user,
            secret=secret,
            audience=example["OS_ID"],
            scopes=["knowledge:read", "knowledge:write", "knowledge:delete"],
        )
        return {"Authorization": f"Bearer {token}"}

    url = "/knowledge/content"
    alice = headers("alice")
    shared = {"company-handbook", "retired-handbook"}
    with closing(SqliteDb(db_file=str(tmp_path / "content.db"))) as db, TestClient(example["app"](db)) as client:

        def visible(token):
            result = client.get(url, headers=token)
            assert result.status_code == 200
            return {row["id"] for row in result.json()["data"]}

        assert visible(alice) == shared | {"alice-notes"}
        assert client.patch(f"{url}/company-handbook", headers=alice, data={"name": "edited"}).status_code == 403
        assert client.delete(f"{url}/company-handbook", headers=alice).status_code == 403
        assert client.delete(f"{url}/bob-notes", headers=alice).status_code == 404
        assert client.delete(url, headers=alice).status_code == 200
        assert visible(alice) == shared
        assert visible(headers("bob")) == shared | {"bob-notes"}


def test_workos_example_checks_issuer_audience_and_permissions(monkeypatch, tmp_path):
    private_key, public_key = generate_rsa_keys()
    key = RSAAlgorithm(RSAAlgorithm.SHA256).prepare_key(public_key)
    jwk = json.loads(RSAAlgorithm.to_jwk(key))
    jwk.update(kid="demo", use="sig", alg="RS256")
    keys = tmp_path / "keys.json"
    keys.write_text(json.dumps({"keys": [jwk]}))
    issuer = "https://example.test/"
    monkeypatch.setenv("WORKOS_ISSUER", issuer)
    monkeypatch.setenv("WORKOS_JWKS_FILE", str(keys))
    monkeypatch.setenv("WORKOS_CLIENT_ID", "local-app")
    example = runpy.run_path(str(EXAMPLES / "workos_byot.py"))

    def headers(permissions, audience="local-app", iss=issuer):
        claims = {
            "sub": "reader",
            "permissions": permissions,
            "scopes": ["agent_os:admin"],
            "iss": iss,
            "aud": audience,
        }
        token = jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "demo"})
        return {"Authorization": f"Bearer {token}"}

    with TestClient(example["app"]()) as client:
        read = ["agents:read"]
        assert client.get("/agents", headers=headers(read)).status_code == 200
        assert client.get("/agents", headers=headers([])).status_code == 403
        assert client.get("/agents", headers=headers(read, audience="other")).status_code == 401
        assert client.get("/agents", headers=headers(read, iss="https://other.test/")).status_code == 401
