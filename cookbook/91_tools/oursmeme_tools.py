"""OursMeme BNB Chain perpetual DEX market analysis and non-custodial calldata builder example.

Queries live Pyth-powered perpetual markets across 11 feeds (BTC, ETH, XAU, XAG, BNB, SOL, XRP, DOGE, HYPE, TRX, PYTH),
evaluates 0.02% (2 bps) OI-balancing fee opportunities, and builds deterministic unsigned EVM calldata without private keys.
"""

from os import getenv

from agno.agent import Agent
from agno.tools.oursmeme import OursMemeTools

tools = OursMemeTools(
    api_base_url=getenv("OURSMEME_API_URL", "https://devapi.ours.meme"),
    default_account=getenv(
        "OURSMEME_ACCOUNT_ADDRESS", "0x1111111111111111111111111111111111111111"
    ),
)

if __name__ == "__main__":
    agent = Agent(
        name="BNB Perp Quant Agent",
        tools=[tools],
        instructions=[
            "Inspect open-interest skew across Pyth perpetual markets on BNB Chain.",
            "Highlight markets where opening on the minority OI side qualifies for the 0.02% (2 bps) OI-balancing fee.",
            "Never request private keys; return unsigned EVM transaction calldata steps only.",
        ],
    )
    agent.print_response(
        "List the top BTC and XAU perpetual markets on OursMeme, check which side gets the 2 bps OI-balancing fee, "
        "and build an unsigned 50 USDC 5x entry on the minority OI side of the deepest BTC market."
    )
