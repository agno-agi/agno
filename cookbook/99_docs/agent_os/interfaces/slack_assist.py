"""Answer Slack questions using the Agno documentation search tool."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.mcp import MCPTools

    db = SqliteDb(db_file="tmp/slack_assist.db")
    agent = Agent(
        id="agno-assist",
        name="Agno Assist",
        model="openai:gpt-6.1-terra",
        tools=[MCPTools(url="https://mcp.agno.com", include_tools=["search_docs"])],
        instructions="""\
Search the Agno docs before answering questions about Agno.
Use a public topic as the search query. Leave private workspace details out.
Include a short code example when useful and link to the docs you used.
""",
        db=db,
        add_history_to_context=True,
        num_history_runs=3,
    )
    return AgentOS(agents=[agent], db=db, interfaces=[Slack(agent=agent)]).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
