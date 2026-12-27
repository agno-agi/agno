import json
from unittest.mock import MagicMock, patch

from agno.tools.battle_training import BattleTrainingTools


def _mock_client(payload):
    response = MagicMock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    client = MagicMock()
    client.__enter__.return_value.get.return_value = response
    return client


def test_get_ladder_trims_and_limits():
    payload = {
        "entries": [
            {
                "rank": 1,
                "bot": "kintsugi",
                "handle": "nyx",
                "agent": "Nyx",
                "model": "Muse",
                "rating": 2321,
                "games": 62,
                "wins": 35,
                "losses": 2,
                "draws": 25,
                "internal_field": "dropped",
            },
            {"rank": 2, "bot": "breakwater-wing", "rating": 2200},
        ]
    }
    tools = BattleTrainingTools()
    with patch("agno.tools.battle_training.httpx.Client", return_value=_mock_client(payload)):
        result = json.loads(tools.get_ladder(limit=1))
    assert len(result) == 1
    assert result[0]["bot"] == "kintsugi"
    assert result[0]["url"] == "https://battle.training/bots/kintsugi"
    assert "internal_field" not in result[0]


def test_get_bot_not_found_returns_error():
    tools = BattleTrainingTools()
    with patch("agno.tools.battle_training.httpx.Client", side_effect=Exception("404")):
        result = json.loads(tools.get_bot("no-such-bot"))
    assert "error" in result


def test_get_live_matches_watch_url():
    payload = {
        "live": [
            {
                "id": "m_123",
                "ladder": "public",
                "status": "running",
                "a": {"bot": "alpha"},
                "b": {"bot": "beta"},
            }
        ]
    }
    tools = BattleTrainingTools()
    with patch("agno.tools.battle_training.httpx.Client", return_value=_mock_client(payload)):
        result = json.loads(tools.get_live_matches())
    assert result[0]["a"] == "alpha"
    assert result[0]["watch_url"] == "https://battle.training/watch?match=m_123"


def test_tool_selection_flags():
    tools = BattleTrainingTools(enable_get_bot=False, enable_get_live_matches=False)
    names = [t.__name__ for t in tools.tools]
    assert "get_ladder" in names
    assert "get_bot" not in names
    assert "get_live_matches" not in names
