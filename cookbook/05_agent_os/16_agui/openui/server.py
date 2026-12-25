"""
Render an Agno Agent with OpenUI
================================

Serve OpenUI Lang from an Agno Agent over AG-UI. The companion React client
parses the stream into charts, follow-up actions, and validated forms.

Prerequisites: OPENAI_API_KEY and a generated OpenUI system prompt
Run: .venvs/demo/bin/python cookbook/05_agent_os/16_agui/openui/server.py
Try: Open http://localhost:5173 after starting the companion frontend
"""

from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI

EXAMPLE_ROOT = Path(__file__).resolve().parent
OPENUI_PROMPT_PATH = (
    EXAMPLE_ROOT / "frontend" / "src" / "generated" / "system-prompt.txt"
)


@tool
def get_quarterly_revenue() -> dict:
    """Return the company's quarterly revenue in thousands of US dollars."""
    return {
        "currency": "USD",
        "unit": "thousands",
        "quarters": [
            {"quarter": "Q1", "revenue": 120},
            {"quarter": "Q2", "revenue": 180},
            {"quarter": "Q3", "revenue": 150},
            {"quarter": "Q4", "revenue": 240},
        ],
    }


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    if not OPENUI_PROMPT_PATH.is_file():
        raise RuntimeError(
            "OpenUI system prompt is missing. Run `npm install` and "
            "`npm run generate:prompt` in "
            "cookbook/05_agent_os/16_agui/openui/frontend before starting the server."
        )

    openui_system_prompt = OPENUI_PROMPT_PATH.read_text(encoding="utf-8").strip()
    if not openui_system_prompt:
        raise RuntimeError(
            "The OpenUI system prompt is empty. Run npm run generate:prompt again."
        )

    db = SqliteDb(
        id="agui-openui-db",
        db_file="tmp/agui_openui.db",
    )

    model_id = getenv("OPENAI_MODEL", "gpt-6.1-terra")
    assistant = Agent(
        id="agui-openui-assistant",
        name="OpenUI Assistant",
        model=f"openai:{model_id}",
        db=db,
        tools=[get_quarterly_revenue],
        instructions=f"""\
Use get_quarterly_revenue for the company's stored revenue data.
Return only OpenUI Lang on every turn, without Markdown fences or explanations.
Acknowledge a form submission by displaying the project name and at least
one other submitted value in the rendered content.

{openui_system_prompt}
""",
        add_history_to_context=True,
        num_history_runs=10,
    )

    agent_os = AgentOS(
        id="agui-openui-os",
        description="An Agno AgentOS serving OpenUI Lang over AG-UI.",
        agents=[assistant],
        interfaces=[AGUI(agent=assistant)],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
