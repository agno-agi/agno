"""Run Python ingestion, AgentOS management and restart in three separate processes."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from agno.agent import Agent
from agno.knowledge import Knowledge
from agno.knowledge.embedder import Embedder
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.os import AgentOS, OSManager
from agno.tools.knowledge import KnowledgeManagementTools

AGENTS = "https://docs.example.com/agents"
TOOLS = "https://docs.example.com/tools"


class LocalEmbedder(Embedder):
    def get_embedding(self, text):
        return [1.0, float("agents" in text), float("tools" in text)]

    def get_embedding_and_usage(self, text):
        return self.get_embedding(text), None

    async def async_get_embedding(self, text):
        return self.get_embedding(text)

    async def async_get_embedding_and_usage(self, text):
        return self.get_embedding_and_usage(text)


class ToolModel(Model):
    """Ask Super Agent to ingest or the Knowledge Agent to search. Echo the real tool result."""

    def invoke(self, messages, **kwargs):
        if messages[-1].role == "tool":
            return ModelResponse(role="assistant", content=messages[-1].content)
        message = messages[-1].content
        if message in (AGENTS, TOOLS):
            function = {"name": "ingest_url", "arguments": json.dumps({"url": message})}
        else:
            function = {"name": "search_knowledge_base", "arguments": '{"query":"agents and tools"}'}
        return ModelResponse(role="assistant", tool_calls=[{"id": "search", "type": "function", "function": function}])

    async def ainvoke(self, messages, **kwargs):
        return self.invoke(messages)

    def invoke_stream(self, messages, **kwargs):
        yield self.invoke(messages)

    async def ainvoke_stream(self, messages, **kwargs):
        yield self.invoke(messages)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


def _storage(schema):
    embedder = LocalEmbedder(dimensions=3)
    if schema:
        from agno.db.postgres import PostgresDb
        from agno.vectordb.pgvector import PgVector

        url = os.environ["AGNO_PAGE_TEST_DB_URL"]
        return PostgresDb(db_url=url, db_schema=schema), PgVector(
            db_url=url, schema=schema, table_name="docs", embedder=embedder
        )

    from agno.db.sqlite import SqliteDb
    from agno.vectordb.lancedb import LanceDb

    return SqliteDb(db_file="docs.db"), LanceDb(uri="lancedb", table_name="docs", embedder=embedder)


def _request(client, url=None):
    endpoint = "/teams/superagent/runs" if url else "/agents/docs/runs"
    response = client.post(endpoint, data={"message": url or "Search docs", "stream": "false"})
    assert response.status_code == 200, response.text
    return response.json()["content"]


def _run(stage, schema):
    db, vector = _storage(schema)
    knowledge = Knowledge(name="Product Docs", content_db=db, vector_db=vector)
    site = {
        AGENTS: "# Agents\n\nLegacy instructions for agents.\n\n## More\n\nLegacy advice.",
        TOOLS: "# Tools\n\nRegister tools.",
    }

    async def fetch(url, **kwargs):
        return url, site[url.removesuffix(".md")].encode()

    with patch("agno.knowledge.reader._website_ingest.afetch_public_page", fetch):
        if stage == "initial":
            assert knowledge.ingest(url=AGENTS, max_pages=1).indexed == [AGENTS]
            return

        model = ToolModel(id="local", name="local", provider="test")
        agent = Agent(id="docs", name="Knowledge Agent", db=db, knowledge=knowledge, model=model, telemetry=False)
        tools = KnowledgeManagementTools(knowledge=knowledge, intelligent=True, max_pages=1)
        server = AgentOS(
            db=db, agents=[agent], manager=OSManager(model=model, tools=[tools], access_docs=False), telemetry=False
        )
        with TestClient(server.get_app()) as client:
            if stage == "manage":
                before = _request(client)
                assert AGENTS in before and "Legacy instructions" in before
                added = json.loads(_request(client, TOOLS))
                assert added["indexed"] == [TOOLS], added
                site[AGENTS] = "# Agents\n\nUpdated instructions."
                changed = json.loads(_request(client, AGENTS))
                assert changed["updated"] == [AGENTS], changed
            after = _request(client)
            assert AGENTS in after and "Updated instructions" in after
            assert TOOLS in after and "Register tools" in after
            assert "Legacy instructions" not in after
            assert knowledge.ingest(url=TOOLS, max_pages=1).skipped == [TOOLS]


@pytest.mark.parametrize("backend", ["lancedb", "pgvector"])
def test_ingestion_persists_across_agentos_restarts(backend, tmp_path):
    pytest.importorskip(backend)
    pytest.importorskip("bs4")
    schema = ""
    if backend == "pgvector":
        if not os.getenv("AGNO_PAGE_TEST_DB_URL"):
            pytest.skip("requires an isolated local AGNO_PAGE_TEST_DB_URL")
        url = make_url(os.environ["AGNO_PAGE_TEST_DB_URL"])
        assert url.host in ("127.0.0.1", "localhost", "::1")
        engine = create_engine(url)
        schema = "ingest_" + uuid4().hex
        with engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        for stage in ("initial", "manage", "restart"):
            subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), stage, schema],
                env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path), AGNO_TELEMETRY="false"),
                cwd=tmp_path,
                check=True,
                timeout=90,
            )
    finally:
        if schema:
            with engine.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            engine.dispose()


if __name__ == "__main__":
    _run(*sys.argv[1:])
