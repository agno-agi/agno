"""
Chart Data from a Prompt
========================

ChartTools checks the chart data and produces a fenced chart block for Agno OS.
This agent charts the numbers you provide.

Prerequisites: OPENAI_API_KEY for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/35_chart_responses/agentos_chart_responses.py
Try: Plot 12 runs on Monday, 18 on Tuesday and 14 on Wednesday.
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.config import AgentOSConfig, ChatConfig
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.tools.chart import ChartTools

    db = SqliteDb(db_file="tmp/agentos_chart_responses.db")

    chart_response_agent = Agent(
        id="chart-response-agent",
        name="Chart Response Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[ChartTools()],
        instructions="""\
Chart only numbers from the user. Ask for missing data before charting.
Include the chart block returned by create_chart exactly as received.
""",
    )

    agent_os = AgentOS(
        id="chart-responses-demo",
        description="AgentOS cookbook for sending chart-ready markdown responses to Agno OS.",
        agents=[chart_response_agent],
        config=AgentOSConfig(
            chat=ChatConfig(
                quick_prompts={
                    "chart-response-agent": [
                        "Plot runs for Monday through Friday: 12, 18, 14, 21, 20.",
                        "Compare tokens: Mon 300 input and 80 output, Tue 400 input and 90 output.",
                        "Make a pie chart of runs: OpenAI 62, Anthropic 28, Google 10.",
                        (
                            "Chart this monthly revenue with the total as the headline value: "
                            "Jan 18K, Feb 21K, Mar 19K, Apr 24K, May 27K, Jun 30K."
                        ),
                    ],
                },
            ),
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
