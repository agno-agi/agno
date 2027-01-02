"""
Unit tests for AgentOSClient.

Tests cover:
1. Client initialization and configuration
2. HTTP method helpers
3. Discovery operations
4. Memory operations
5. Session operations
6. Eval operations
7. Knowledge operations
8. Run operations
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agno.client import AgentOSClient


def test_init_with_base_url():
    """Verify basic initialization with base URL."""
    client = AgentOSClient(base_url="http://localhost:7777")
    assert client.base_url == "http://localhost:7777"
    assert client.timeout == 60


def test_init_strips_trailing_slash():
    """Verify trailing slash is removed from base URL."""
    client = AgentOSClient(base_url="http://localhost:7777/")
    assert client.base_url == "http://localhost:7777"


def test_init_with_custom_timeout():
    """Verify custom timeout is respected."""
    client = AgentOSClient(base_url="http://localhost:7777", timeout=120)
    assert client.timeout == 120


@pytest.mark.asyncio
async def test_get_method():
    """Verify _aget method makes correct HTTP request."""
    client = AgentOSClient(base_url="http://localhost:7777")

    mock_response = MagicMock()
    mock_response.json.return_value = {"data": "test"}
    mock_response.raise_for_status = MagicMock()
    mock_response.content = b'{"data": "test"}'

    mock_http_client = MagicMock()
    mock_http_client.request = AsyncMock(return_value=mock_response)

    with patch("agno.client.os.get_default_async_client", return_value=mock_http_client):
        result = await client._aget("/test-endpoint")

        mock_http_client.request.assert_called_once()
        call_args = mock_http_client.request.call_args
        assert call_args[0][0] == "GET"
        assert "http://localhost:7777/test-endpoint" in str(call_args)
        assert result == {"data": "test"}


@pytest.mark.asyncio
async def test_post_method():
    """Verify _apost method makes correct HTTP request."""
    client = AgentOSClient(base_url="http://localhost:7777")

    mock_response = MagicMock()
    mock_response.json.return_value = {"created": True}
    mock_response.raise_for_status = MagicMock()
    mock_response.content = b'{"created": true}'

    mock_http_client = MagicMock()
    mock_http_client.request = AsyncMock(return_value=mock_response)

    with patch("agno.client.os.get_default_async_client", return_value=mock_http_client):
        result = await client._apost("/test-endpoint", {"key": "value"})

        mock_http_client.request.assert_called_once()
        call_args = mock_http_client.request.call_args
        assert call_args[0][0] == "POST"
        assert result == {"created": True}


@pytest.mark.asyncio
async def test_patch_method():
    """Verify _apatch method makes correct HTTP request."""
    client = AgentOSClient(base_url="http://localhost:7777")

    mock_response = MagicMock()
    mock_response.json.return_value = {"updated": True}
    mock_response.raise_for_status = MagicMock()
    mock_response.content = b'{"updated": true}'

    mock_http_client = MagicMock()
    mock_http_client.request = AsyncMock(return_value=mock_response)

    with patch("agno.client.os.get_default_async_client", return_value=mock_http_client):
        result = await client._apatch("/test-endpoint", {"key": "value"})

        mock_http_client.request.assert_called_once()
        call_args = mock_http_client.request.call_args
        assert call_args[0][0] == "PATCH"
        assert result == {"updated": True}


@pytest.mark.asyncio
async def test_delete_method():
    """Verify _adelete method makes correct HTTP request."""
    client = AgentOSClient(base_url="http://localhost:7777")

    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.content = b""

    mock_http_client = MagicMock()
    mock_http_client.request = AsyncMock(return_value=mock_response)

    with patch("agno.client.os.get_default_async_client", return_value=mock_http_client):
        await client._adelete("/test-endpoint")

        mock_http_client.request.assert_called_once()
        call_args = mock_http_client.request.call_args
        assert call_args[0][0] == "DELETE"


@pytest.mark.asyncio
async def test_get_config():
    """Verify get_config returns ConfigResponse."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "os_id": "test-os",
        "name": "Test OS",
        "description": "Test description",
        "databases": ["db-1"],
        "agents": [],
        "teams": [],
        "workflows": [],
        "interfaces": [],
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        config = await client.aget_config()

        mock_get.assert_called_once_with("/config", headers=None)
        assert config.os_id == "test-os"
        assert config.name == "Test OS"


@pytest.mark.asyncio
async def test_get_agent():
    """Verify get_agent returns AgentResponse."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "agent-1",
        "name": "Test Agent",
        "model": {"name": "GPT-4o", "model": "gpt-4o", "provider": "openai"},
        "tools": {"calculator": {"name": "calculator"}},
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        agent = await client.aget_agent("agent-1")

        mock_get.assert_called_once_with("/agents/agent-1", headers=None)
        assert agent.id == "agent-1"
        assert agent.name == "Test Agent"


@pytest.mark.asyncio
async def test_get_team():
    """Verify get_team returns TeamResponse."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "team-1",
        "name": "Test Team",
        "model": {"name": "GPT-4o", "model": "gpt-4o", "provider": "openai"},
        "members": [],
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        team = await client.aget_team("team-1")

        mock_get.assert_called_once_with("/teams/team-1", headers=None)
        assert team.id == "team-1"
        assert team.name == "Test Team"


@pytest.mark.asyncio
async def test_get_workflow():
    """Verify get_workflow returns WorkflowResponse."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "workflow-1",
        "name": "Test Workflow",
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        workflow = await client.aget_workflow("workflow-1")

        mock_get.assert_called_once_with("/workflows/workflow-1", params={}, headers=None)
        assert workflow.id == "workflow-1"
        assert workflow.name == "Test Workflow"


@pytest.mark.asyncio
async def test_get_workflow_with_version():
    """Verify aget_workflow passes version as query param."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "workflow-1",
        "name": "Test Workflow v2",
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        workflow = await client.aget_workflow("workflow-1", version=2)

        mock_get.assert_called_once_with("/workflows/workflow-1", params={"version": 2}, headers=None)
        assert workflow.id == "workflow-1"
        assert workflow.name == "Test Workflow v2"


def test_get_workflow_sync():
    """Verify sync get_workflow passes version as query param."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "workflow-1",
        "name": "Test Workflow v3",
    }
    with patch.object(client, "_get") as mock_get:
        mock_get.return_value = mock_data
        workflow = client.get_workflow("workflow-1", version=3)

        mock_get.assert_called_once_with("/workflows/workflow-1", params={"version": 3}, headers=None)
        assert workflow.id == "workflow-1"
        assert workflow.name == "Test Workflow v3"


def test_get_workflow_sync_no_version():
    """Verify sync get_workflow without version sends empty params."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "workflow-1",
        "name": "Test Workflow",
    }
    with patch.object(client, "_get") as mock_get:
        mock_get.return_value = mock_data
        workflow = client.get_workflow("workflow-1")

        mock_get.assert_called_once_with("/workflows/workflow-1", params={}, headers=None)
        assert workflow.id == "workflow-1"
        assert workflow.name == "Test Workflow"


@pytest.mark.asyncio
async def test_create_memory():
    """Verify create_memory creates a new memory."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "memory_id": "mem-123",
        "memory": "User likes blue",
        "user_id": "user-1",
        "topics": ["preferences"],
    }
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        memory = await client.create_memory(
            memory="User likes blue",
            user_id="user-1",
            topics=["preferences"],
        )

        mock_post.assert_called_once()
        assert memory.memory_id == "mem-123"
        assert memory.memory == "User likes blue"


@pytest.mark.asyncio
async def test_get_memory():
    """Verify get_memory retrieves a memory."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "memory_id": "mem-123",
        "memory": "User likes blue",
        "user_id": "user-1",
        "topics": ["preferences"],
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        memory = await client.get_memory("mem-123")

        assert "mem-123" in str(mock_get.call_args)
        assert memory.memory_id == "mem-123"


@pytest.mark.asyncio
async def test_list_memories():
    """Verify list_memories returns paginated memories."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "data": [
            {
                "memory_id": "mem-1",
                "memory": "Memory 1",
                "user_id": "user-1",
                "topics": [],
            }
        ],
        "meta": {"page": 1, "limit": 20, "total": 1, "total_pages": 1},
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        result = await client.list_memories(user_id="user-1")

        assert len(result.data) == 1
        assert result.data[0].memory_id == "mem-1"


@pytest.mark.asyncio
async def test_update_memory():
    """Verify update_memory updates a memory."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "memory_id": "mem-123",
        "memory": "Updated memory",
        "user_id": "user-1",
        "topics": ["updated"],
    }
    with patch.object(client, "_apatch", new_callable=AsyncMock) as mock_patch:
        mock_patch.return_value = mock_data
        memory = await client.update_memory(
            memory_id="mem-123",
            memory="Updated memory",
            user_id="user-1",
        )

        mock_patch.assert_called_once()
        assert memory.memory == "Updated memory"


@pytest.mark.asyncio
async def test_delete_memory():
    """Verify delete_memory deletes a memory."""
    client = AgentOSClient(base_url="http://localhost:7777")
    with patch.object(client, "_adelete", new_callable=AsyncMock) as mock_delete:
        await client.delete_memory("mem-123", user_id="user-1")
        mock_delete.assert_called_once()


@pytest.mark.asyncio
async def test_list_sessions():
    """Verify list_sessions returns paginated sessions."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "data": [
            {
                "session_id": "sess-1",
                "session_name": "Test Session",
            }
        ],
        "meta": {"page": 1, "limit": 20, "total": 1, "total_pages": 1},
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        result = await client.get_sessions()

        assert len(result.data) == 1
        assert result.data[0].session_id == "sess-1"


@pytest.mark.asyncio
async def test_create_session():
    """Verify create_session creates a new session."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "agent_session_id": "agent-sess-123",
        "session_id": "sess-123",
        "session_name": "New Session",
        "agent_id": "agent-1",
        "user_id": "user-1",
    }
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        session = await client.create_session(agent_id="agent-1", user_id="user-1")

        mock_post.assert_called_once()
        assert session.session_id == "sess-123"


@pytest.mark.asyncio
async def test_get_session():
    """Verify get_session retrieves a session."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "agent_session_id": "agent-sess-123",
        "session_id": "sess-123",
        "session_name": "Test Session",
        "agent_id": "agent-1",
        "user_id": "user-1",
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        session = await client.get_session("sess-123")

        assert "sess-123" in str(mock_get.call_args)
        assert session.session_id == "sess-123"


@pytest.mark.asyncio
async def test_delete_session():
    """Verify delete_session deletes a session."""
    client = AgentOSClient(base_url="http://localhost:7777")
    with patch.object(client, "_adelete", new_callable=AsyncMock) as mock_delete:
        await client.delete_session("sess-123")
        mock_delete.assert_called_once()


@pytest.mark.asyncio
async def test_list_eval_runs():
    """Verify list_eval_runs returns paginated evals."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "data": [
            {
                "id": "eval-1",
                "name": "Test Eval",
                "eval_type": "accuracy",
                "eval_data": {"score": 0.95},
            }
        ],
        "meta": {"page": 1, "limit": 20, "total": 1, "total_pages": 1},
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        result = await client.list_eval_runs()

        assert len(result.data) == 1
        assert result.data[0].id == "eval-1"


@pytest.mark.asyncio
async def test_get_eval_run():
    """Verify get_eval_run retrieves an eval."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "eval-123",
        "name": "Test Eval",
        "eval_type": "accuracy",
        "eval_data": {"score": 0.95},
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        eval_run = await client.get_eval_run("eval-123")

        assert "eval-123" in str(mock_get.call_args)
        assert eval_run.id == "eval-123"


@pytest.mark.asyncio
async def test_run_eval_suite():
    """Verify run_eval_suite posts the selection to the suite's run route."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {"id": "run-1", "eval_type": "suite", "eval_data": {"summary": {"total": 1}}}
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        eval_run = await client.run_eval_suite("math-quality", tag="smoke")

        assert mock_post.call_args.args[0] == "/eval-suites/math-quality/runs"
        assert mock_post.call_args.args[1] == {"tag": "smoke", "default_timeout": 120}
        assert eval_run.id == "run-1"


@pytest.mark.asyncio
async def test_run_eval_suite_from_body():
    """Verify run_eval_suite_from_body posts the cases to /eval-suites."""
    from agno.os.routers.evals.schemas import EvalSuiteCaseInput

    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {"id": "run-2", "eval_type": "suite", "eval_data": {"summary": {"total": 1}}}
    case = EvalSuiteCaseInput(name="mul", agent_id="math-tutor", input="17 * 23", criteria="391")
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        eval_run = await client.run_eval_suite_from_body(name="nightly", cases=[case])

        assert mock_post.call_args.args[0] == "/eval-suites"
        assert mock_post.call_args.args[1]["cases"][0]["agent_id"] == "math-tutor"
        assert eval_run.id == "run-2"
        assert "version" not in mock_post.call_args.args[1]
        await client.run_eval_suite_from_body(name="nightly", cases=[case], version=3)
        assert mock_post.call_args.args[1]["version"] == 3


@pytest.mark.asyncio
async def test_cancel_eval_run():
    """Verify cancel_eval_run cancels an eval run."""
    client = AgentOSClient(base_url="http://localhost:7777")
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = None
        await client.cancel_eval_run("run-1", db_id="main-db")

        mock_post.assert_called_once()
        assert mock_post.call_args.args[0] == "/eval-runs/run-1/cancel"
        assert mock_post.call_args.kwargs["params"] == {"db_id": "main-db"}


@pytest.mark.asyncio
async def test_list_content():
    """Verify list_content returns paginated content."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "data": [
            {
                "id": "content-1",
                "name": "Test Document",
            }
        ],
        "meta": {"page": 1, "limit": 20, "total": 1, "total_pages": 1},
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        result = await client.list_knowledge_content()

        assert len(result.data) == 1
        assert result.data[0].id == "content-1"


@pytest.mark.asyncio
async def test_get_content():
    """Verify get_content retrieves content."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "id": "content-123",
        "name": "Test Document",
    }
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        content = await client.get_knowledge_content("content-123")

        assert "content-123" in str(mock_get.call_args)
        assert content.id == "content-123"


@pytest.mark.asyncio
async def test_search_knowledge():
    """Verify search_knowledge searches the knowledge base."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "data": [
            {
                "id": "result-1",
                "content": "Matching content",
            }
        ],
        "meta": {"page": 1, "limit": 20, "total": 1, "total_pages": 1},
    }
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        result = await client.search_knowledge(query="test query")

        mock_post.assert_called_once()
        assert len(result.data) == 1


@pytest.mark.asyncio
async def test_get_knowledge_config():
    """Verify get_knowledge_config returns config."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {}
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        await client.get_knowledge_config()

        assert "/knowledge/config" in str(mock_get.call_args)


@pytest.mark.asyncio
async def test_run_agent():
    """Verify run_agent executes an agent run."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "run_id": "run-123",
        "agent_id": "agent-1",
        "content": "Hello! How can I help?",
        "created_at": 1234567890,
    }
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        result = await client.run_agent(
            agent_id="agent-1",
            message="Hello",
        )

        mock_post.assert_called_once()
        assert result.run_id == "run-123"
        assert result.content == "Hello! How can I help?"


@pytest.mark.asyncio
async def test_run_team():
    """Verify run_team executes a team run."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "run_id": "run-123",
        "team_id": "team-1",
        "content": "Team response",
        "created_at": 1234567890,
    }
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        result = await client.run_team(
            team_id="team-1",
            message="Hello team",
        )

        mock_post.assert_called_once()
        assert result.run_id == "run-123"


@pytest.mark.asyncio
async def test_run_workflow():
    """Verify run_workflow executes a workflow run."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "run_id": "run-123",
        "workflow_id": "workflow-1",
        "content": "Workflow output",
        "created_at": 1234567890,
    }
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_data
        result = await client.run_workflow(
            workflow_id="workflow-1",
            message="Start workflow",
        )

        mock_post.assert_called_once()
        assert result.run_id == "run-123"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
async def test_edit_queued_run_posts_the_new_message_as_a_form(kind):
    client = AgentOSClient(base_url="http://localhost:7777")
    body = {"run_id": "run-123", "session_id": "s1", "status": "PENDING"}
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = body
        edit = getattr(client, f"edit_queued_{kind}_run")
        assert await edit(f"{kind}-1", "run-123", "final wording", session_id="s1") == body

        mock_post.assert_called_once_with(
            f"/{kind}s/{kind}-1/runs/run-123/edit",
            {"message": "final wording", "session_id": "s1"},
            headers=None,
            as_form=True,
        )


@pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
def test_edit_queued_run_sync_posts_the_new_message_as_a_form(kind):
    client = AgentOSClient(base_url="http://localhost:7777")
    body = {"run_id": "run-123", "session_id": "s1", "status": "PENDING"}
    with patch.object(client, "_request", return_value=body) as mock_request:
        edit = getattr(client, f"edit_queued_{kind}_run_sync")
        assert edit(f"{kind}-1", "run-123", "final wording", session_id="s1") == body

        mock_request.assert_called_once_with(
            "POST",
            f"/{kind}s/{kind}-1/runs/run-123/edit",
            data={"message": "final wording", "session_id": "s1"},
            headers=None,
            as_form=True,
        )


@pytest.mark.asyncio
async def test_cancel_agent_run():
    """Verify cancel_agent_run cancels a run."""
    client = AgentOSClient(base_url="http://localhost:7777")
    with patch.object(client, "_apost", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = None
        await client.cancel_agent_run("agent-1", "run-123")

        mock_post.assert_called_once()
        assert "/agents/agent-1/runs/run-123/cancel" in str(mock_post.call_args)


@pytest.mark.asyncio
async def test_headers_passed_through():
    """Verify headers are passed through to requests."""
    client = AgentOSClient(base_url="http://localhost:7777")
    mock_data = {
        "os_id": "test-os",
        "name": "Test OS",
        "databases": ["db-1"],
        "agents": [],
        "teams": [],
        "workflows": [],
        "interfaces": [],
    }

    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_data
        headers = {"Authorization": "Bearer test-token", "X-Custom": "value"}
        await client.aget_config(headers=headers)

        mock_get.assert_called_once_with("/config", headers=headers)


# Streaming Methods Tests


@pytest.mark.asyncio
async def test_run_agent_stream_returns_typed_events():
    """Verify run_agent_stream yields typed RunOutputEvent objects."""
    from agno.run.agent import RunCompletedEvent, RunContentEvent, RunStartedEvent

    client = AgentOSClient(base_url="http://localhost:7777")

    # Mock SSE lines
    mock_lines = [
        'data: {"event": "RunStarted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
        'data: {"event": "RunContent", "content": "Hello", "content_type": "str", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
        'data: {"event": "RunCompleted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
    ]

    async def async_generator():
        for line in mock_lines:
            yield line

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()

        events = []
        async for event in client.run_agent_stream("agent-123", "test message"):
            events.append(event)

        assert len(events) == 3
        assert isinstance(events[0], RunStartedEvent)
        assert isinstance(events[1], RunContentEvent)
        assert events[1].content == "Hello"
        assert isinstance(events[2], RunCompletedEvent)


@pytest.mark.asyncio
async def test_stream_handles_invalid_json():
    """Verify invalid JSON is logged and skipped."""
    from agno.run.agent import RunCompletedEvent, RunStartedEvent

    client = AgentOSClient(base_url="http://localhost:7777")

    mock_lines = [
        'data: {"event": "RunStarted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
        "data: {invalid json}",  # Bad JSON
        'data: {"event": "RunCompleted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
    ]

    async def async_generator():
        for line in mock_lines:
            yield line

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()

        events = []
        with patch("agno.utils.log.logger") as mock_logger:
            async for event in client.run_agent_stream("agent-123", "test"):
                events.append(event)

            # Should skip invalid event and continue
            assert len(events) == 2
            assert isinstance(events[0], RunStartedEvent)
            assert isinstance(events[1], RunCompletedEvent)
            assert mock_logger.exception.called


@pytest.mark.asyncio
async def test_stream_handles_unknown_event_type():
    """Verify unknown event types are logged and skipped."""
    from agno.run.agent import RunCompletedEvent, RunStartedEvent

    client = AgentOSClient(base_url="http://localhost:7777")

    mock_lines = [
        'data: {"event": "RunStarted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
        'data: {"event": "FutureEventType", "data": "something"}',  # Unknown type
        'data: {"event": "RunCompleted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
    ]

    async def async_generator():
        for line in mock_lines:
            yield line

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()

        events = []
        with patch("agno.utils.log.logger") as mock_logger:
            async for event in client.run_agent_stream("agent-123", "test"):
                events.append(event)

            # Should skip unknown event and continue
            assert len(events) == 2
            assert isinstance(events[0], RunStartedEvent)
            assert isinstance(events[1], RunCompletedEvent)
            assert mock_logger.exception.called


@pytest.mark.asyncio
async def test_stream_handles_empty_lines():
    """Verify empty lines and comments are skipped."""
    from agno.run.agent import RunCompletedEvent, RunStartedEvent

    client = AgentOSClient(base_url="http://localhost:7777")

    mock_lines = [
        "",  # Empty line
        ": comment",  # SSE comment
        'data: {"event": "RunStarted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
        "",  # Another empty line
        'data: {"event": "RunCompleted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
    ]

    async def async_generator():
        for line in mock_lines:
            yield line

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()

        events = []
        async for event in client.run_agent_stream("agent-123", "test"):
            events.append(event)

        # Should only yield actual events
        assert len(events) == 2
        assert isinstance(events[0], RunStartedEvent)
        assert isinstance(events[1], RunCompletedEvent)


@pytest.mark.asyncio
async def test_run_team_stream_returns_typed_events():
    """Verify run_team_stream yields BaseTeamRunEvent objects."""
    from agno.run.agent import RunCompletedEvent, RunStartedEvent

    client = AgentOSClient(base_url="http://localhost:7777")

    # Team runs can emit agent events
    mock_lines = [
        'data: {"event": "RunStarted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
        'data: {"event": "RunCompleted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
    ]

    async def async_generator():
        for line in mock_lines:
            yield line

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()

        events = []
        async for event in client.run_team_stream("team-123", "test message"):
            events.append(event)

        assert len(events) == 2
        assert isinstance(events[0], RunStartedEvent)
        assert isinstance(events[1], RunCompletedEvent)


@pytest.mark.asyncio
async def test_run_workflow_stream_returns_typed_events():
    """Verify run_workflow_stream yields WorkflowRunOutputEvent objects."""
    from agno.run.agent import RunCompletedEvent, RunStartedEvent

    client = AgentOSClient(base_url="http://localhost:7777")

    # Workflow runs can emit agent events
    mock_lines = [
        'data: {"event": "RunStarted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
        'data: {"event": "RunCompleted", "run_id": "run-123", "agent_id": "agent-1", "created_at": 1234567890}',
    ]

    async def async_generator():
        for line in mock_lines:
            yield line

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()

        events = []
        async for event in client.run_workflow_stream("workflow-123", "test message"):
            events.append(event)

        assert len(events) == 2
        assert isinstance(events[0], RunStartedEvent)
        assert isinstance(events[1], RunCompletedEvent)


@pytest.mark.asyncio
async def test_run_workflow_stream_parses_step_progress_with_its_step_identity():
    """A function step's progress arrives typed, not skipped as an unknown event."""
    import json

    from agno.run.workflow import StepProgressEvent, WorkflowCompletedEvent

    client = AgentOSClient(base_url="http://localhost:7777")
    progress = {
        "event": "StepProgress",
        "created_at": 1234567890,
        "workflow_id": "sync-docs",
        "run_id": "run-123",
        "session_id": "session-123",
        "step_id": "step-123",
        "step_name": "reconcile",
        "step_index": 0,
        "attempt": 2,
        "content": "Processed 1 of 2 pages (1 updated, 0 failed)",
        "data": {"stage": "publishing", "discovered": 2, "processed": 1, "updated": 1, "failed": 0},
    }
    mock_lines = [
        "data: " + json.dumps(progress),
        'data: {"event": "WorkflowCompleted", "run_id": "run-123", "created_at": 1234567890}',
    ]

    async def async_generator():
        for line in mock_lines:
            yield line

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()
        events = [event async for event in client.run_workflow_stream("sync-docs", '{"reason": "test"}')]

    assert [type(event) for event in events] == [StepProgressEvent, WorkflowCompletedEvent]
    event = events[0]
    assert event.content == progress["content"] and event.data == progress["data"]
    assert (event.run_id, event.session_id) == ("run-123", "session-123")
    assert (event.step_name, event.step_index, event.step_id, event.attempt) == ("reconcile", 0, "step-123", 2)


@pytest.mark.asyncio
async def test_run_workflow_stream_forwards_request_headers():
    client = AgentOSClient(base_url="http://localhost:7777")
    headers = {"Authorization": "Bearer test-token"}

    async def async_generator():
        return
        yield

    with patch.object(client, "_astream_post_form_data") as mock_stream:
        mock_stream.return_value = async_generator()
        assert [event async for event in client.run_workflow_stream("sync-docs", "go", headers=headers)] == []

    mock_stream.assert_called_once_with(
        "/workflows/sync-docs/runs", {"message": "go", "stream": "true"}, headers=headers
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


@pytest.mark.asyncio
async def test_get_session_runs_without_limit_returns_list():
    client = AgentOSClient(base_url="http://localhost:7777")
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = [{"run_id": "run-0", "run_index": 0, "agent_id": "agent-1"}]
        result = await client.get_session_runs("session-1")

        assert isinstance(result, list)
        assert result[0].run_index == 0
        assert "limit" not in mock_get.call_args.kwargs["params"]


@pytest.mark.asyncio
async def test_get_session_runs_with_limit_returns_runs_page():
    from agno.os.schema import RunsPage

    client = AgentOSClient(base_url="http://localhost:7777")
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {
            "data": [{"run_id": "run-3", "run_index": 3, "team_id": "team-1"}],
            "meta": {"limit": 1, "total_count": 5, "has_more": True, "oldest_run_index": 3, "newest_run_index": 3},
        }
        result = await client.get_session_runs("session-1", limit=1, before_run_index=4)

        assert isinstance(result, RunsPage)
        assert result.data[0].run_index == 3
        assert result.meta.has_more is True
        assert result.meta.oldest_run_index == 3
        params = mock_get.call_args.kwargs["params"]
        assert params["limit"] == 1
        assert params["before_run_index"] == 4


@pytest.mark.asyncio
async def test_get_session_runs_keeps_positional_arguments():
    """limit and the cursors are appended, so existing positional db_id/table/headers still bind correctly."""
    client = AgentOSClient(base_url="http://localhost:7777")
    with patch.object(client, "_aget", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = []
        await client.get_session_runs("session-1", None, None, None, None, "db-1", "table-1", {"X-Test": "1"})

        params = mock_get.call_args.kwargs["params"]
        assert params == {"db_id": "db-1", "table": "table-1"}
        assert mock_get.call_args.kwargs["headers"] == {"X-Test": "1"}


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
async def test_native_refresh_client(sync):
    from agno.client import Wait
    from agno.run.base import RunStatus

    client = AgentOSClient("https://local.invalid")
    pending = {"run_id": "r", "knowledge_id": "docs", "status": "PENDING", "created_at": 1}
    done = dict(pending, status="CANCELLED")
    calls = []

    def request(method, path, **kwargs):
        calls.append((method, path))
        if path == "/knowledge/refresh":
            assert kwargs["params"] == {"knowledge_id": "docs"}
            assert kwargs["headers"] == {"Idempotency-Key": "release"}
            assert kwargs["data"] == {"reason": "deploy", "force": True, "reindex": True}
            return pending
        return done if path.endswith("/cancel") or len(calls) > 3 else pending

    client._request = request
    client._arequest = AsyncMock(side_effect=request)

    async def call(method, *args, **kwargs):
        if sync:
            return getattr(client, method + "_sync")(*args, **kwargs)
        return await getattr(client, method)(*args, **kwargs)

    receipt = await call(
        "refresh_knowledge", "docs", reason="deploy", force=True, reindex=True, idempotency_key="release"
    )
    assert receipt.run_id == "r"
    assert (await call("get_knowledge_refresh", "r")).status == RunStatus.pending
    assert (await call("cancel_knowledge_refresh", "r")).status == RunStatus.cancelled
    assert (await call("wait_for_knowledge_refresh", "r", wait=Wait(timeout=1))).status == RunStatus.cancelled
    assert calls == [
        ("POST", "/knowledge/refresh"),
        ("GET", "/knowledge/refresh/r"),
        ("POST", "/knowledge/refresh/r/cancel"),
        ("GET", "/knowledge/refresh/r"),
    ]
    with pytest.raises(ValueError, match="different refresh"):
        await call("get_knowledge_refresh", "wrong")


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
async def test_knowledge_status_and_preview_client(sync):
    client = AgentOSClient("https://local.invalid")
    headers = {"X-Test": "value"}
    collection = dict(knowledge_id="docs", name="Guide", source="https://docs.example.org")

    def request(method, path, **kwargs):
        assert kwargs["headers"] == headers and kwargs["params"] == {"knowledge_id": "docs"}
        if method == "GET":
            assert path == "/knowledge/status"
            return [dict(collection, page_count=3, history_available=True, actions=["refresh"], active=[])]
        assert method == "POST" and path == "/knowledge/refresh/preview"
        assert kwargs["data"] == {"force": False, "reindex": True}
        return dict(
            collection,
            published=3,
            discovered=1,
            new=0,
            needs_inspection=1,
            potentially_removed=2,
            complete=True,
            issue_count=0,
            force=False,
            reindex=True,
            shrink_blocked=True,
            future_field="ignored",
        )

    client._request = request
    client._arequest = AsyncMock(side_effect=request)

    async def call(method, **kwargs):
        if sync:
            return getattr(client, method + "_sync")("docs", headers=headers, **kwargs)
        return await getattr(client, method)("docs", headers=headers, **kwargs)

    assert (await call("get_knowledge_status"))[0].page_count == 3
    assert (await call("preview_knowledge_refresh", reindex=True)).shrink_blocked
    collection["knowledge_id"] = "other"
    with pytest.raises(ValueError, match="different knowledge_id"):
        await call("get_knowledge_status")
    with pytest.raises(ValueError, match="different knowledge_id"):
        await call("preview_knowledge_refresh", reindex=True)
