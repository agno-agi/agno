"""Review a web search before the toolkit sends it."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[
            WebSearchTools(
                enable_news=False,
                fixed_max_results=3,
                requires_confirmation_tools=["web_search"],
            )
        ],
        instructions="Use web_search once. If declined, skip the search.",
    )
    run = agent.run("Look up the latest photos from the James Webb Space Telescope.")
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
