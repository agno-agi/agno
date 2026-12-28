"""Read current project status from session state before the leader delegates."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.team import Team


def project_status(session_state: dict) -> str:
    return f"Project: Atlas. Open release blockers: {session_state['blockers']}."


writer = Agent(
    name="Writer",
    role="Draft concise project updates.",
    model="openai:gpt-6.1-terra",
)
team = Team(
    members=[writer],
    # Let Agno supply the current context on every turn.
    model=OpenAIResponses(id="gpt-6.1-terra", store=False),
    instructions="""\
Give the writer the project name and blocker count when delegating.
Return the writer's update.
""",
    context=project_status,
)

if __name__ == "__main__":
    result = team.run(
        "Ask the writer for a one-sentence release update.",
        session_state={"blockers": 3},
    )
    result.raise_for_status()
    for call in result.tools or []:
        if call.tool_name == "delegate_task_to_member":
            print("Task for Writer:", (call.tool_args or {}).get("task"))
            break
    else:
        print("The leader answered without delegating.")
    print(result.content)
