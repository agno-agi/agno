"""
AgentOS Chart Team
==================

Demonstrates a Team whose members each render inline charts with ChartTools and
whose leader assembles them into one report.

Each member owns one view of the data and the tool that reads it: the Usage
Analyst charts activity trends from `get_daily_usage`, the Cost Analyst charts
spend from `get_spend_by_model`. The leader delegates to both and returns a
single response that keeps every member chart block verbatim, so Agno OS renders
a multi-chart report from one team run.

The tools simulate recent usage and costs with illustrative rates. SQLite
stores the conversation. No billing account or warehouse is queried.

Prerequisites: export OPENAI_API_KEY=...
Run: .venvs/demo/bin/python cookbook/05_agent_os/35_chart_responses/agentos_chart_team.py
Try: ask the Growth Review Team "Review the last 30 days of usage and cost."
"""

import json
from datetime import date, timedelta

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.config import AgentOSConfig, ChatConfig
from agno.team import Team
from fastapi import FastAPI

MODELS = {"gpt-5.6-luna": 0.62, "claude-sonnet-5-5": 0.28, "gemini-3-flash": 0.10}
INPUT_PRICE_PER_1K = 0.0025
OUTPUT_PRICE_PER_1K = 0.01


def get_daily_usage(days: int = 30) -> str:
    """Get daily platform activity: runs, sessions, and active users per day.

    Args:
        days (int): Number of days to include, counting back from today. Defaults to 30.

    Returns:
        str: JSON list of {date, runs, sessions, active_users} rows, oldest first.
    """
    days = max(1, min(days, 90))
    today = date.today()
    rows = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        growth = days - offset
        weekend_dip = 0.6 if day.weekday() >= 5 else 1.0
        runs = int((180 + growth * 9) * weekend_dip)
        rows.append(
            {
                "date": day.isoformat(),
                "runs": runs,
                "sessions": int(runs * 0.55),
                "active_users": int(runs * 0.2),
            }
        )
    return json.dumps(rows)


def get_spend_by_model(days: int = 30) -> str:
    """Get token usage and estimated spend per model over a window.

    Args:
        days (int): Number of days to include, counting back from today. Defaults to 30.

    Returns:
        str: JSON with {window_days, total_cost_usd, models: [{model, input_tokens, output_tokens, cost_usd}]}.
    """
    days = max(1, min(days, 90))
    total_runs = sum(row["runs"] for row in json.loads(get_daily_usage(days)))
    models = []
    total_cost = 0.0
    for model, share in MODELS.items():
        runs = total_runs * share
        input_tokens = int(runs * 1800)
        output_tokens = int(runs * 420)
        cost = (input_tokens / 1000) * INPUT_PRICE_PER_1K + (
            output_tokens / 1000
        ) * OUTPUT_PRICE_PER_1K
        total_cost += cost
        models.append(
            {
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": round(cost, 2),
            }
        )
    return json.dumps(
        {
            "window_days": days,
            "total_cost_usd": round(total_cost, 2),
            "models": models,
        }
    )


def app() -> FastAPI:
    from agno.tools.chart import ChartTools

    db = SqliteDb(db_file="tmp/agentos_chart_team.db")

    usage_analyst = Agent(
        id="usage-analyst",
        name="Usage Analyst",
        role="Chart activity trends: runs, sessions, and active users over time.",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[get_daily_usage, ChartTools()],
        instructions="""\
Call get_daily_usage before charting. Use only the sample data returned.
Plot one line or area chart keyed by date. For long windows, aggregate
runs by week to keep the chart under 31 rows.
""",
    )

    cost_analyst = Agent(
        id="cost-analyst",
        name="Cost Analyst",
        role="Chart spend: token usage and cost broken down by model or provider.",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[get_spend_by_model, ChartTools()],
        instructions="""\
Call get_spend_by_model before charting. Never invent numbers.
Use stacked bars to compare input and output tokens across models.
Use a pie chart for share of spend by model.
""",
    )

    growth_review_team = Team(
        id="growth-review-team",
        name="Growth Review Team",
        description="Reviews platform usage and cost with one chart per member.",
        model="openai:gpt-6.1-terra",
        db=db,
        members=[usage_analyst, cost_analyst],
        instructions="""\
Ask both analysts to review the same time window.
Include every returned chart block verbatim under a short heading.
Close with three bullets relating sample usage to estimated cost.
""",
        delegate_to_all_members=True,
        show_members_responses=True,
    )

    agent_os = AgentOS(
        id="chart-team-demo",
        description="AgentOS cookbook for a Team that renders multi-chart reports in Agno OS.",
        teams=[growth_review_team],
        config=AgentOSConfig(
            chat=ChatConfig(
                quick_prompts={
                    "growth-review-team": [
                        "Review the last 30 days of usage and cost.",
                        "Which model is driving most of our token spend this week?",
                        "Show a two-week trend for active users and a cost breakdown by model.",
                    ],
                },
            ),
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
