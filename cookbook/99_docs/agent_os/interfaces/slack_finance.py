"""Use reasoning and web search to compare two company reports in Slack."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.reasoning import ReasoningTools
    from agno.tools.websearch import WebSearchTools

    analyst = Agent(
        id="report-analyst",
        name="Report Analyst",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file="tmp/slack_reports.db"),
        tools=[ReasoningTools(add_instructions=True), WebSearchTools()],
        instructions="""Look up the companies' public earnings releases.
Use the reasoning tools to check whether the periods and units are comparable.
Summarize the figures in a table with links. Flag gaps and avoid investment advice.""",
        add_history_to_context=True,
        num_history_runs=3,
        add_datetime_to_context=True,
    )
    return AgentOS(agents=[analyst], interfaces=[Slack(agent=analyst)]).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
