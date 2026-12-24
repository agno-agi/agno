"""Review two different tool calls independently."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool
from agno.tools.websearch import WebSearchTools


@tool(requires_confirmation=True)
def read_club_notes() -> str:
    """Read the local astronomy club’s notes about Jupiter."""
    return "On Friday we saw four of Jupiter’s moons through the club telescope."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[
            read_club_notes,
            WebSearchTools(
                enable_news=False,
                fixed_max_results=2,
                requires_confirmation_tools=["web_search"],
            ),
        ],
        instructions="""\
Request read_club_notes and web_search once each.
Summarize only approved results. Skip any source the reader declines.
""",
    )
    run = agent.run(
        "Compare the astronomy club notes with a web search for Jupiter’s moons."
    )
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_confirmation and request.tool_execution:
                call = request.tool_execution
                print(call.tool_name, call.tool_args)
                if input("Allow this call? [y/N] ").strip().lower() == "y":
                    request.confirm()
                else:
                    request.reject("The user declined this call. Do not retry it.")

        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )

    run.raise_for_status()
    print(run.content)
