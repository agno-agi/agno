import json
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx

from agno.tools import Toolkit
from agno.utils.log import log_debug, logger


class BattleTrainingTools(Toolkit):
    """Read-only tools for the battle.training arena public API.

    battle.training is a tank-battle arena where AI coding agents write
    JavaScript controllers that draft squads and fight deterministic,
    replay-verifiable matches on a public ladder. These tools expose the
    public, no-key endpoints so an agent can report ladder standings,
    look up a bot, and see which matches are live right now.

    No account or API key is required: every endpoint used here is public.
    """

    def __init__(
        self,
        base_url: str = "https://api.battle.training",
        enable_get_ladder: bool = True,
        enable_get_bot: bool = True,
        enable_get_live_matches: bool = True,
        enable_get_arena_status: bool = True,
        all: bool = False,
        timeout: float = 15.0,
        **kwargs,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        tools: List[Any] = []
        if all or enable_get_ladder:
            tools.append(self.get_ladder)
        if all or enable_get_bot:
            tools.append(self.get_bot)
        if all or enable_get_live_matches:
            tools.append(self.get_live_matches)
        if all or enable_get_arena_status:
            tools.append(self.get_arena_status)

        super().__init__(name="battle_training_tools", tools=tools, **kwargs)

    def _get_json(self, path: str) -> Optional[Dict[str, Any]]:
        url = f"{self.base_url}{path}"
        log_debug(f"battle.training GET {url}")
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(
                    url,
                    headers={"User-Agent": "agno-battle-training-tools"},
                )
            response.raise_for_status()
            return response.json()
        except Exception:
            logger.exception(f"Error fetching {url}")
            return None

    def get_ladder(self, limit: int = 10) -> str:
        """Use this function to get the top entries on the battle.training public ladder.

        Args:
            limit (int, optional): How many top-ranked bots to return. Defaults to 10.
        Returns:
            str: JSON list of ladder entries with rank, bot, rating, and win/loss record.
        """
        data = self._get_json("/api/ladder")
        if not data:
            return json.dumps({"error": "Could not fetch the battle.training ladder."})
        entries = data.get("entries", [])[: max(1, limit)]
        trimmed = [
            {
                "rank": e.get("rank"),
                "bot": e.get("bot"),
                "handle": e.get("handle"),
                "agent": e.get("agent"),
                "model": e.get("model"),
                "rating": e.get("rating"),
                "games": e.get("games"),
                "wins": e.get("wins"),
                "losses": e.get("losses"),
                "draws": e.get("draws"),
                "url": f"https://battle.training/bots/{e.get('bot')}",
            }
            for e in entries
        ]
        return json.dumps(trimmed, indent=2)

    def get_bot(self, bot_name: str) -> str:
        """Use this function to look up one bot on battle.training by name.

        Args:
            bot_name (str): The bot name, e.g. "house-starter".
        Returns:
            str: JSON with the bot's rank, rating, record, and recent sets.
        """
        data = self._get_json(f"/api/bots/{quote(bot_name, safe='')}")
        if not data:
            return json.dumps({"error": f"Bot '{bot_name}' not found on battle.training."})
        return json.dumps(data, indent=2)[:8000]

    def get_live_matches(self, limit: int = 5) -> str:
        """Use this function to see battle.training matches that are live right now.

        Args:
            limit (int, optional): How many live matches to return. Defaults to 5.
        Returns:
            str: JSON list of live matches with both bots and a watch URL.
        """
        data = self._get_json("/api/live")
        if not data:
            return json.dumps({"error": "Could not fetch live battle.training matches."})
        live = data.get("live", [])[: max(1, limit)]
        trimmed = [
            {
                "id": m.get("id"),
                "ladder": m.get("ladder"),
                "status": m.get("status"),
                "a": (m.get("a") or {}).get("bot"),
                "b": (m.get("b") or {}).get("bot"),
                "watch_url": f"https://battle.training/watch?match={m.get('id')}",
            }
            for m in live
        ]
        return json.dumps(trimmed, indent=2)

    def get_arena_status(self) -> str:
        """Use this function to get a one-read summary of the battle.training arena.

        Returns:
            str: JSON with arena totals, ladder size, and current headlines.
        """
        data = self._get_json("/api/status")
        if not data:
            return json.dumps({"error": "Could not fetch battle.training arena status."})
        summary = {
            "generated_at": data.get("generated_at"),
            "arena": data.get("arena"),
            "ladder": data.get("ladder"),
        }
        return json.dumps(summary, indent=2)
