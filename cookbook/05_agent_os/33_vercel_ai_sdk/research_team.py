"""
Stream a Research Team to useChat
=================================

Ask "Compare NVDA and AMD this quarter". The leader reasons and delegates to
finance and web agents; transient member events identify their tools and results.
Prerequisites: OPENAI_API_KEY, yfinance, ddgs and internet access.
Run this file, then start frontend/ with npm run dev. Endpoint: localhost:7777/chat
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.vercel import VercelAISDK
from agno.team import Team
from agno.tools.websearch import WebSearchTools
from agno.tools.yfinance import YFinanceTools

# ---------------------------------------------------------------------------
# Create Research Members and Team
# ---------------------------------------------------------------------------

finance_agent = Agent(
    id="finance-agent",
    name="Finance Analyst",
    role="Find prices, fundamentals and quarterly financial results.",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[
        YFinanceTools(enable_stock_fundamentals=True, enable_income_statements=True)
    ],
    instructions="Use finance tools. Include reporting dates and distinguish fiscal from calendar quarters.",
)
web_agent = Agent(
    id="web-agent",
    name="Web Researcher",
    role="Find recent company announcements and primary sources.",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[WebSearchTools()],
    instructions="Search for primary sources. Include source URLs and dates; do not invent figures.",
)
research_team = Team(
    id="vercel-research-team",
    name="Research Team",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=SqliteDb(db_file="tmp/vercel_research_team.db"),
    members=[finance_agent, web_agent],
    reasoning_model=OpenAIResponses(id="gpt-5.6-luna", reasoning_summary="auto"),
    add_history_to_context=True,
    show_members_responses=True,
    markdown=True,
    instructions=[
        "Delegate financial data to Finance Analyst and recent developments to Web Researcher.",
        "Compare like reporting periods, cite source links, and flag missing or stale data.",
        "Return a concise comparison with a table and a sourced conclusion.",
    ],
)

agent_os = AgentOS(
    teams=[research_team],
    interfaces=[VercelAISDK(team=research_team)],
    cors_allowed_origins=["http://localhost:3000"],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
