"""OursMeme perpetual DEX and zero-lockup LP toolkit for BNB Smart Chain."""

from __future__ import annotations

import json
from os import getenv
from typing import Any

import httpx

from agno.tools import Toolkit
from agno.utils.log import log_debug, logger

DEFAULT_OURSMEME_API_URL = "https://devapi.ours.meme"


def compute_oi_fee_hint(long_pct: float) -> dict[str, Any]:
    """Return which side qualifies for the 0.02% (2 bps) OI-balancing fee."""
    if long_pct < 50.0:
        return {
            "minority_open_side": "long",
            "minority_open_fee_bps": 2.0,
            "standard_fee_bps": 3.5,
        }
    if long_pct > 50.0:
        return {
            "minority_open_side": "short",
            "minority_open_fee_bps": 2.0,
            "standard_fee_bps": 3.5,
        }
    return {
        "minority_open_side": None,
        "minority_open_fee_bps": 3.5,
        "standard_fee_bps": 3.5,
    }


class OursMemeTools(Toolkit):
    """Toolkit for querying Pyth-powered perpetual markets and building non-custodial EVM calldata on OursMeme (BNB Chain).

    Supports 11 Pyth Network real-time price feeds (BTC, ETH, XAU, XAG, BNB, SOL, XRP, DOGE, HYPE, TRX, PYTH),
    0.02% (2 bps) OI-balancing fees / 0.035% (3.5 bps) standard fees (0% profit haircut), zero-lockup GM/MLV
    liquidity pools, and SubaccountRouter bounded session-key delegation without exposing raw private keys.
    """

    def __init__(
        self,
        api_base_url: str | None = None,
        default_account: str | None = None,
        delegated_agent: str | None = None,
        enable_list_markets: bool = True,
        enable_get_market_quote: bool = True,
        enable_get_account: bool = True,
        enable_build_open_position: bool = True,
        enable_build_close_position: bool = True,
        enable_build_deposit_lp: bool = True,
        all: bool = False,
        timeout: int = 20,
        **kwargs: Any,
    ) -> None:
        resolved_url = api_base_url or getenv("OURSMEME_API_URL") or DEFAULT_OURSMEME_API_URL
        self.api_base_url = resolved_url.rstrip("/")
        self.default_account = default_account or getenv("OURSMEME_ACCOUNT_ADDRESS")
        self.delegated_agent = delegated_agent or getenv("OURSMEME_AGENT_ADDRESS")
        self.http_timeout = timeout

        tools: list[Any] = []
        if all or enable_list_markets:
            tools.append(self.list_perpetual_markets)
        if all or enable_get_market_quote:
            tools.append(self.get_market_quote)
        if all or enable_get_account:
            tools.append(self.get_account_portfolio)
        if all or enable_build_open_position:
            tools.append(self.build_open_position_tx)
        if all or enable_build_close_position:
            tools.append(self.build_close_position_tx)
        if all or enable_build_deposit_lp:
            tools.append(self.build_deposit_lp_tx)

        super().__init__(name="oursmeme_tools", tools=tools, **kwargs)

    def _post_tool(self, tool_name: str, payload: dict[str, Any]) -> Any:
        clean_payload = {k: v for k, v in payload.items() if v is not None}
        url = f"{self.api_base_url}/api/agent/tools/{tool_name}"
        log_debug(f"Calling OursMeme endpoint {url}")
        response = httpx.post(url, json=clean_payload, timeout=self.http_timeout)
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict) or body.get("code") != 0:
            msg = body.get("msg") if isinstance(body, dict) else "unexpected payload"
            raise ValueError(f"OursMeme {tool_name} returned error: {msg}")
        return body.get("data")

    def list_perpetual_markets(
        self,
        under: str | None = None,
        coin_margined: bool = False,
        limit: int = 20,
    ) -> str:
        """List Pyth-powered perpetual markets on OursMeme with OI-skew 0.02% (2 bps) fee hints and funding rates.

        Args:
            under: Optional Pyth underlying symbol (BTC, ETH, XAU, XAG, BNB, SOL, XRP, DOGE, HYPE, TRX, PYTH).
            coin_margined: True for meme-token-margined markets, False for USDC-margined markets.
            limit: Maximum number of markets to return (1-100).

        Returns:
            JSON string of markets enriched with `oi_fee_hint`.
        """
        try:
            bounded_limit = max(1, min(int(limit), 100))
            data = self._post_tool(
                "list_markets",
                {
                    "under": under,
                    "coinMargined": coin_margined,
                    "sort": "vol24h",
                    "order": "desc",
                    "limit": bounded_limit,
                    "officialOnly": False,
                },
            )
            raw_markets = data.get("markets", []) if isinstance(data, dict) else []
            markets: list[dict[str, Any]] = []
            for item in raw_markets:
                entry = dict(item)
                long_pct = entry.get("longPct")
                if isinstance(long_pct, int | float):
                    entry["oi_fee_hint"] = compute_oi_fee_hint(float(long_pct))
                markets.append(entry)
            total = data.get("total", len(markets)) if isinstance(data, dict) else len(markets)
            return json.dumps({"total": total, "markets": markets})
        except (httpx.HTTPError, ValueError, TypeError) as e:
            logger.exception(e)
            return json.dumps({"error": f"Failed to list OursMeme markets: {e}"})

    def get_market_quote(self, market: str) -> str:
        """Fetch full market parameters, contract addresses, and live Pyth Network bid/ask quote.

        Args:
            market: Market contract address, short slug, token address, or official underlying symbol (e.g. BTC).

        Returns:
            JSON string with market metadata and live Pyth bid/ask prices.
        """
        try:
            market_data = self._post_tool("get_market", {"market": market})
            quote_data = self._post_tool("get_price", {"market": market})
            return json.dumps({"market": market_data, "quote": quote_data})
        except (httpx.HTTPError, ValueError, TypeError) as e:
            logger.exception(e)
            return json.dumps({"error": f"Failed to fetch market quote for {market}: {e}"})

    def get_account_portfolio(self, account: str | None = None) -> str:
        """Inspect open perpetual positions, zero-lockup GM/MLV LP shares, and Coin-Days USDC dividends.

        Args:
            account: EVM wallet address to inspect (defaults to configured `default_account`).

        Returns:
            JSON string with open positions, pending orders, and LP balances.
        """
        target_account = account or self.default_account
        if not target_account:
            return json.dumps({"error": "An EVM `account` address is required."})
        try:
            data = self._post_tool("get_account", {"account": target_account})
            return json.dumps({"account": target_account, "portfolio": data})
        except (httpx.HTTPError, ValueError, TypeError) as e:
            logger.exception(e)
            return json.dumps({"error": f"Failed to fetch account {target_account}: {e}"})

    def build_open_position_tx(
        self,
        market: str,
        side: str,
        collateral_usdc: float,
        leverage: float,
        account: str | None = None,
        slippage_pct: float = 0.3,
        limit_price: float | None = None,
        take_profit: float | None = None,
        stop_loss: float | None = None,
    ) -> str:
        """Build non-custodial unsigned EVM transaction steps to open a long or short perpetual position.

        Args:
            market: Market contract address, short slug, or official underlying symbol.
            side: 'long' or 'short'.
            collateral_usdc: Collateral amount in USD (minimum 10 USDC).
            leverage: Leverage multiplier within market bounds.
            account: Signer or treasury EVM wallet address (defaults to `default_account`).
            slippage_pct: Maximum acceptable slippage percentage (default 0.3).
            limit_price: Optional trigger price for limit entry.
            take_profit: Optional take-profit trigger price.
            stop_loss: Optional stop-loss trigger price.

        Returns:
            JSON string with deterministic unsigned EVM steps (`to`, `data`, `value`, `chainId`, `maxGasPriceWei`).
        """
        target_account = account or self.default_account
        if not target_account:
            return json.dumps({"error": "An EVM `account` address is required to build transaction calldata."})
        normalized_side = side.strip().lower()
        if normalized_side not in {"long", "short"}:
            return json.dumps({"error": "`side` must be either 'long' or 'short'."})
        try:
            data = self._post_tool(
                "build_open_position",
                {
                    "account": target_account,
                    "market": market,
                    "side": normalized_side,
                    "collateralUsdc": float(collateral_usdc),
                    "leverage": float(leverage),
                    "slippagePct": float(slippage_pct),
                    "limitPrice": limit_price,
                    "takeProfit": take_profit,
                    "stopLoss": stop_loss,
                    "agent": self.delegated_agent,
                },
            )
            return json.dumps(data)
        except (httpx.HTTPError, ValueError, TypeError) as e:
            logger.exception(e)
            return json.dumps({"error": f"Failed to build open position calldata: {e}"})

    def build_close_position_tx(
        self,
        market: str,
        side: str,
        account: str | None = None,
        size_usd: float | None = None,
        slippage_pct: float = 0.3,
    ) -> str:
        """Build non-custodial unsigned EVM transaction steps to close a full or partial perpetual position.

        Args:
            market: Market contract address, short slug, or official underlying symbol.
            side: Existing position side to close ('long' or 'short').
            account: Signer or treasury EVM wallet address (defaults to `default_account`).
            size_usd: Optional USD notional size to partially close; omit to close 100%.
            slippage_pct: Maximum acceptable slippage percentage (default 0.3).

        Returns:
            JSON string with unsigned EVM transaction steps.
        """
        target_account = account or self.default_account
        if not target_account:
            return json.dumps({"error": "An EVM `account` address is required to build transaction calldata."})
        normalized_side = side.strip().lower()
        if normalized_side not in {"long", "short"}:
            return json.dumps({"error": "`side` must be either 'long' or 'short'."})
        try:
            data = self._post_tool(
                "build_close_position",
                {
                    "account": target_account,
                    "market": market,
                    "side": normalized_side,
                    "sizeUsd": size_usd,
                    "slippagePct": float(slippage_pct),
                    "agent": self.delegated_agent,
                },
            )
            return json.dumps(data)
        except (httpx.HTTPError, ValueError, TypeError) as e:
            logger.exception(e)
            return json.dumps({"error": f"Failed to build close position calldata: {e}"})

    def build_deposit_lp_tx(
        self,
        market: str,
        account: str | None = None,
        usdc: float | None = None,
        tokens: float | None = None,
    ) -> str:
        """Build non-custodial unsigned EVM transaction steps to deposit liquidity into a zero-lockup GM/MLV pool.

        Args:
            market: Market contract address, short slug, or official underlying symbol.
            account: EVM wallet address (defaults to `default_account`).
            usdc: USDC amount for USDC-margined pools.
            tokens: Token amount for meme-token-margined pools.

        Returns:
            JSON string with unsigned EVM transaction steps.
        """
        target_account = account or self.default_account
        if not target_account:
            return json.dumps({"error": "An EVM `account` address is required to build transaction calldata."})
        if usdc is None and tokens is None:
            return json.dumps({"error": "Provide either `usdc` or `tokens` for LP deposit."})
        try:
            data = self._post_tool(
                "build_deposit_lp",
                {
                    "account": target_account,
                    "market": market,
                    "usdc": usdc,
                    "tokens": tokens,
                },
            )
            return json.dumps(data)
        except (httpx.HTTPError, ValueError, TypeError) as e:
            logger.exception(e)
            return json.dumps({"error": f"Failed to build LP deposit calldata: {e}"})
