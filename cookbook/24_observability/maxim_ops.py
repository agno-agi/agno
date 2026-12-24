"""Trace delegated news and market data requests in Maxim."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.db.in_memory import InMemoryDb
    from agno.team import Team
    from agno.tools.websearch import WebSearchTools
    from agno.tools.yfinance import YFinanceTools
    from maxim import Maxim
    from maxim.logger.agno import instrument_agno

    # Maxim instruments the member agents. Look for their delegated tasks.
    instrument_agno(Maxim().logger())

    researcher = Agent(
        name="Web Agent",
        role="Search the web for company news.",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        instructions="Always include sources.",
    )
    analyst = Agent(
        name="Finance Agent",
        role="Look up stock prices and financial data.",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="Use tables to display data.",
    )

    team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher, analyst],
        db=InMemoryDb(),
        add_history_to_context=True,
        instructions="""\
Delegate news questions to the Web Agent and market data requests to the Finance Agent.
Use their findings to answer the question and include the sources.
""",
    )

    print("Ask about a public company. Type 'exit' or 'quit' to stop.")
    while True:
        question = input("You: ").strip()
        if question.lower() in {"exit", "quit"}:
            break
        if not question:
            continue

        response = team.run(question, session_id="finance-demo")
        response.raise_for_status()
        print("Team:", response.content)
