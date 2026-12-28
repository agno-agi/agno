import sys
import types
from unittest.mock import MagicMock, patch

from fastapi import APIRouter

from agno.db.in_memory import InMemoryDb
from agno.os.app import AgentOS


def test_a2a_interface_without_auth_logs_warning(monkeypatch):
    os_app = AgentOS(db=InMemoryDb(), a2a_interface=True)
    mock_a2a = MagicMock()
    mock_a2a.get_router.return_value = APIRouter()
    fake_a2a_mod = types.ModuleType("agno.os.interfaces.a2a")
    fake_a2a_mod.A2A = MagicMock(return_value=mock_a2a)
    monkeypatch.setitem(sys.modules, "agno.os.interfaces.a2a", fake_a2a_mod)

    with (
        patch("agno.os.app.log_warning") as mock_warn,
        patch.object(os_app, "_auth_configured", return_value=False),
    ):
        os_app.get_app()

    assert any("without authentication configured" in call.args[0] for call in mock_warn.call_args_list)
