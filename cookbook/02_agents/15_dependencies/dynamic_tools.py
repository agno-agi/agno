"""Offer a project lookup only when a project is selected for this run."""

from datetime import datetime, timezone

from agno.agent import Agent
from agno.run import RunContext


def get_time() -> str:
    """Return the current UTC time."""
    return datetime.now(timezone.utc).isoformat()


def get_runtime_tools(run_context: RunContext):
    project = (run_context.session_state or {}).get("project")
    if not project:
        return [get_time]

    def get_project() -> str:
        """Return the selected project name."""
        return project

    return [get_time, get_project]


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=get_runtime_tools,
    cache_callables=False,
    instructions="""Call get_time to report the current UTC time.
If get_project is available, call it and include the project name.""",
)

if __name__ == "__main__":
    agent.print_response(
        "What is the current context?",
        session_id="demo",
        session_state={"project": "Spring release"},
    )
    agent.print_response(
        "What is the current context?",
        session_id="demo",
        session_state={"project": None},
    )
