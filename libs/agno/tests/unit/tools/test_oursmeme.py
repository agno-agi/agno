"""Unit tests for OursMemeTools toolkit."""

import json
from unittest.mock import MagicMock, patch

from agno.tools.oursmeme import OursMemeTools, compute_oi_fee_hint

MOCK_ACCOUNT = "0x1111111111111111111111111111111111111111"
MOCK_MARKET = "0xd1b0c9a30d23c7abfb1e88dfa5a9cf31e12a6ba2"


def _mock_httpx_response(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = payload
    return resp


def test_compute_oi_fee_hint() -> None:
    assert compute_oi_fee_hint(25.0) == {
        "minority_open_side": "long",
        "minority_open_fee_bps": 2.0,
        "standard_fee_bps": 3.5,
    }
    assert compute_oi_fee_hint(80.0) == {
        "minority_open_side": "short",
        "minority_open_fee_bps": 2.0,
        "standard_fee_bps": 3.5,
    }
    assert compute_oi_fee_hint(50.0)["minority_open_side"] is None


def test_list_perpetual_markets_enriches_fee_hints() -> None:
    toolkit = OursMemeTools(api_base_url="https://devapi.ours.meme")
    api_body = {
        "code": 0,
        "data": {
            "total": 1,
            "markets": [
                {
                    "sym": "BTC1",
                    "under": "BTC",
                    "longPct": 35.5,
                    "address": MOCK_MARKET,
                }
            ],
        },
    }

    with patch("httpx.post", return_value=_mock_httpx_response(api_body)) as mock_post:
        result = json.loads(toolkit.list_perpetual_markets(under="BTC", limit=5))

    assert result["total"] == 1
    assert result["markets"][0]["oi_fee_hint"]["minority_open_side"] == "long"
    assert result["markets"][0]["oi_fee_hint"]["minority_open_fee_bps"] == 2.0
    mock_post.assert_called_once()


def test_build_open_position_tx_returns_unsigned_steps() -> None:
    toolkit = OursMemeTools(
        api_base_url="https://devapi.ours.meme",
        default_account=MOCK_ACCOUNT,
    )
    api_body = {
        "code": 0,
        "data": {
            "summary": "Open long BTC",
            "steps": [
                {
                    "step": 1,
                    "chainId": 97,
                    "to": "0xb217366D33cA8d58becc4BFb1dbfaCeAaBd16c4b",
                    "data": "0xac9650d8",
                    "value": "2190000000000000",
                    "maxGasPriceWei": "500000000",
                }
            ],
        },
    }

    with patch("httpx.post", return_value=_mock_httpx_response(api_body)) as mock_post:
        result = json.loads(
            toolkit.build_open_position_tx(
                market=MOCK_MARKET,
                side="long",
                collateral_usdc=50.0,
                leverage=5.0,
            )
        )

    assert len(result["steps"]) == 1
    assert result["steps"][0]["chainId"] == 97
    sent_json = mock_post.call_args.kwargs["json"]
    assert sent_json["account"] == MOCK_ACCOUNT
    assert sent_json["side"] == "long"


def test_validation_guards() -> None:
    toolkit = OursMemeTools()
    missing_acct = json.loads(toolkit.build_open_position_tx(market="BTC", side="long", collateral_usdc=50, leverage=5))
    assert "error" in missing_acct

    toolkit_with_acct = OursMemeTools(default_account=MOCK_ACCOUNT)
    bad_side = json.loads(
        toolkit_with_acct.build_open_position_tx(market="BTC", side="sideways", collateral_usdc=50, leverage=5)
    )
    assert "error" in bad_side

    missing_lp = json.loads(toolkit_with_acct.build_deposit_lp_tx(market=MOCK_MARKET))
    assert "error" in missing_lp
