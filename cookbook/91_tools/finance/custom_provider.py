"""Look up fictional closing prices with a provider that runs locally."""

from argparse import ArgumentParser

from agno.tools.finance import (
    FinanceProvider,
    FinanceProviderError,
    FinanceTools,
    ProviderStatus,
    Quote,
    SymbolMatch,
    register_provider,
)

# Company, closing price and previous close for a single sample day.
PRICES = {
    "ACME": ("Acme Robotics", 41.25, 40.10),
    "GLOBX": ("Globex Corporation", 128.40, 130.00),
}


class InternalPrices(FinanceProvider):
    id = "internal"
    name = "Fictional closing prices"
    capabilities = frozenset({"get_quote", "search_symbols"})

    def status(self) -> ProviderStatus:
        return ProviderStatus(ok=True, detail=f"{len(PRICES)} symbols loaded")

    def search_symbols(self, query: str, limit: int = 5) -> list[SymbolMatch]:
        matches = [
            SymbolMatch(symbol=symbol, name=name, exchange="INTERNAL", type="EQUITY")
            for symbol, (name, _, _) in PRICES.items()
            if query.lower() in f"{symbol} {name}".lower()
        ]
        return matches[:limit]

    def get_quote(self, symbol: str) -> Quote:
        if symbol not in PRICES:
            raise FinanceProviderError(f"Unknown sample symbol: {symbol}")
        name, price, previous = PRICES[symbol]
        change = round(price - previous, 2)
        return Quote(
            symbol=symbol,
            name=name,
            price=price,
            previous_close=previous,
            change=change,
            change_percent=round(change / previous * 100, 2),
            currency="USD",
            as_of="2026-08-18T20:00:00+00:00",
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--summarize", action="store_true", help="Send the fictional quotes to OpenAI."
    )
    args = parser.parse_args()

    register_provider(InternalPrices.id, InternalPrices)
    finance = FinanceTools(provider="internal")
    print("Available tools:", finance.registered_tools)
    print(finance.search_symbols("Acme"))
    print(finance.get_quote("ACME"))
    print(finance.get_quote("GLOBX"))

    if args.summarize:
        from agno.agent import Agent

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[finance],
            instructions="""\
Use only the fictional closing prices. Include the date and change for each stock.
If the table does not have a symbol, say so.
""",
        )
        result = agent.run("How did Acme and Globex close on the sample day?")
        result.raise_for_status()
        if not result.tools:
            raise RuntimeError("The agent skipped the sample table.")
        print(result.content)
