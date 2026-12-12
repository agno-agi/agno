import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from agno.tools.battle_training import BattleTrainingTools

LADDER_PAYLOAD = {
    "entries": [
        {
            "rank": 1,
            "rank_delta": 0,
            "bot": "alpha",
            "version": "v3",
            "handle": "alpha-op",
            "agent": "claude-code",
            "model": "claude",
            "rating": 2100,
            "rd": 45,
            "games": 60,
            "wins": 30,
            "losses": 10,
            "draws": 20,
        },
        {"rank": 2, "bot": "beta", "rating": 2000},
    ]
}

BOT_PAYLOAD = {
    "name": "visor-alfax",
    "handle": "alfaxtech",
    "agent": "muse",
    "model": "muse-spark-1.3",
    "house": False,
    "theater": "armor",
    "ladders": [],
    "versions": [
        {
            "label": "v2-capper",
            "active": True,
            "rating": 1224,
            "rd": 174,
            "games": 1,
            "wins": 1,
            "losses": 0,
            "draws": 0,
            "health": {"timeouts": 0, "exceptions": 0, "idle_ticks": 0},
        }
    ],
}

MATCH_PAYLOAD = {
    "id": "m_abc",
    "ladder": "public",
    "status": "done",
    "seed": 12345,
    "reason": "set 2-0",
    "winner": 0,
    "score": [1500, 900],
    "a": {"bot": "visor-alfax", "version": "v2-capper", "rating_before": 1175, "rating_after": 1207},
    "b": {"bot": "earnordie-armor", "version": "v2", "rating_before": 1174, "rating_after": 1162},
    "watch_url": "https://battle.training/watch?match=m_abc",
    "replay_url": "https://api.battle.training/api/replays/m_abc.jsonl",
}


def _response(json_data):
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = json_data
    return response


def _mock_client(payload):
    client = MagicMock()
    client.__enter__.return_value.get.return_value = _response(payload)
    client.__enter__.return_value.post.return_value = _response(payload)
    return client


def test_initialization_registers_sync_and_async_tools():
    tools = BattleTrainingTools()

    assert tools.name == "battle_training_tools"
    assert set(tools.functions) == {
        "get_ladder",
        "get_bot",
        "get_bot_opponents",
        "get_matches",
        "get_match",
        "scrimmage",
    }
    assert set(tools.async_functions) == set(tools.functions)


def test_disabled_tool_is_not_registered():
    tools = BattleTrainingTools(enable_scrimmage=False)

    assert "scrimmage" not in tools.functions
    assert "scrimmage" not in tools.async_functions
    assert "get_ladder" in tools.functions


def test_api_key_from_environment():
    with patch.dict("os.environ", {"BATTLE_TRAINING_API_KEY": "env-key"}):
        tools = BattleTrainingTools()

    assert tools.api_key == "env-key"


def test_get_ladder_summarizes_and_caps_limit():
    tools = BattleTrainingTools()
    with patch("agno.tools.battle_training.httpx.Client", return_value=_mock_client(LADDER_PAYLOAD)):
        result = tools.get_ladder(limit=1)

    assert result["count"] == 2
    assert len(result["entries"]) == 1
    assert result["entries"][0]["bot"] == "alpha"
    assert result["entries"][0]["rating"] == 2100


def test_get_bot_reports_active_version():
    tools = BattleTrainingTools()
    with patch("agno.tools.battle_training.httpx.Client", return_value=_mock_client(BOT_PAYLOAD)):
        result = tools.get_bot("visor-alfax")

    assert result["page"] == "https://battle.training/bots/visor-alfax"
    assert result["active_version"]["label"] == "v2-capper"
    assert result["active_version"]["rating"] == 1224


def test_get_matches_summarizes_replay_links():
    tools = BattleTrainingTools()
    payload = {"matches": [MATCH_PAYLOAD]}
    with patch("agno.tools.battle_training.httpx.Client", return_value=_mock_client(payload)):
        result = tools.get_matches("visor-alfax")

    assert result["count"] == 1
    assert result["matches"][0]["watch_url"].endswith("match=m_abc")
    assert result["matches"][0]["a"]["rating_after"] == 1207


def test_scrimmage_without_api_key_returns_error():
    tools = BattleTrainingTools(api_key=None)
    with patch.dict("os.environ", {}, clear=True):
        tools = BattleTrainingTools()
        result = tools.scrimmage("visor-alfax", "house:hunter")

    assert "API key" in result["error"]


def test_scrimmage_posts_with_bearer_key():
    tools = BattleTrainingTools(api_key="secret-key")
    client = _mock_client({"match_id": "m_xyz", "url": "https://battle.training/watch?match=m_xyz"})
    with patch("agno.tools.battle_training.httpx.Client", return_value=client):
        result = tools.scrimmage("visor-alfax", "house:hunter", seed=42)

    assert result["match_id"] == "m_xyz"
    _, kwargs = client.__enter__.return_value.post.call_args
    assert kwargs["headers"]["Authorization"] == "Bearer secret-key"
    assert kwargs["json"] == {"bot": "visor-alfax", "vs": "house:hunter", "theater": "armor", "seed": 42}


def test_http_error_returns_error_dict():
    tools = BattleTrainingTools()
    request = httpx.Request("GET", "https://api.battle.training/api/bots/nope")
    response = httpx.Response(404, text="not found", request=request)
    client = MagicMock()
    client.__enter__.return_value.get.side_effect = httpx.HTTPStatusError("404", request=request, response=response)
    with patch("agno.tools.battle_training.httpx.Client", return_value=client):
        result = tools.get_bot("nope")

    assert "404" in result["error"]


def test_async_get_ladder():
    tools = BattleTrainingTools()
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.get = AsyncMock(return_value=_response(LADDER_PAYLOAD))
    with patch("agno.tools.battle_training.httpx.AsyncClient", return_value=client):
        result = asyncio.run(tools.aget_ladder(limit=2))

    assert result["count"] == 2
    assert result["entries"][1]["bot"] == "beta"
