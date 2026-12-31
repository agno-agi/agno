"""
Ask the MCP client's user to resolve paused runs
================================================

When an agent, team or workflow served over MCP pauses for a tool confirmation
or for user input, AgentOS asks the client's user through MCP elicitation and
continues the run, instead of returning a PAUSED result for continue_run. A team
asks about its members' pauses too, and the question names the member that asks.
A workflow asks about its steps (a confirmation, a form, a route or an output
review) and about an agent or team paused inside a step, naming the step.

It asks only when the client supports elicitation. Other clients still get the
PAUSED result. Set MCPConfig(elicit_on_pause=False) to always return it.

Prerequisites: OPENAI_API_KEY
Run: python cookbook/05_agent_os/14_mcp/elicitation.py
Try: in another terminal, run elicitation_client.py
"""

from typing import Optional

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.team import Team
from agno.tools import tool
from agno.workflow import Step, Workflow
from agno.workflow.types import (
    HumanReview,
    OnReject,
    StepInput,
    StepOutput,
    UserInputField,
)

# ---------------------------------------------------------------------------
# Create an MCP-enabled AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-elicitation-db", db_file="tmp/mcp_elicitation.db")


@tool(requires_confirmation=True)
def restart_service(service: str) -> str:
    """Restart a service. The caller confirms before it runs."""
    return f"Restarted {service}"


@tool(requires_user_input=True, user_input_fields=["replicas"])
def scale_service(service: str, replicas: Optional[int] = None) -> str:
    """Scale a service. The caller chooses the number of replicas."""
    return f"Scaled {service} to {replicas} replicas"


operations_agent = Agent(
    id="operations-agent",
    name="Operations Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[restart_service, scale_service],
    instructions=(
        "Call restart_service or scale_service as soon as you are asked to. "
        "Do not ask for confirmation or for the replica count in chat: the tools ask the user."
    ),
)

# The same tools on a member of a team: run_team asks about the member's pauses
operator = Agent(
    id="operator",
    name="Operator",
    role="Restarts and scales services with restart_service and scale_service",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[restart_service, scale_service],
    instructions=(
        "Call restart_service or scale_service as soon as you are asked to. "
        "Do not ask for confirmation or for the replica count in chat: the tools ask the user."
    ),
)

operations_team = Team(
    id="operations-team",
    name="Operations Team",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    members=[operator],
    instructions=(
        "Delegate every service request to the Operator right away, even when details such as the "
        "replica count are missing: the Operator's tools ask the user. Never ask the user in chat. "
        "If the user declines a request, report that it was declined and do not try it again."
    ),
)


# A workflow asks for the version with a form, confirms the deploy step, and lets its
# agent step ask before restart_service runs
def prepare_release(step_input: StepInput) -> StepOutput:
    user_input = (step_input.additional_data or {}).get("user_input") or {}
    return StepOutput(
        content=f"Prepared release {user_input.get('version')} of the payments service"
    )


def deploy_release(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Deployed. {step_input.previous_step_content}")


release_agent = Agent(
    id="release-agent",
    name="Release Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[restart_service],
    instructions=(
        "Restart the payments service with restart_service right away. "
        "Do not ask for confirmation in chat: the tool asks the user."
    ),
)

release_workflow = Workflow(
    id="release-workflow",
    name="Release Workflow",
    db=db,
    steps=[
        Step(
            name="prepare",
            executor=prepare_release,
            human_review=HumanReview(
                requires_user_input=True,
                user_input_message="Which version should be released?",
                user_input_schema=[UserInputField(name="version", field_type="str")],
            ),
        ),
        Step(
            name="deploy",
            executor=deploy_release,
            human_review=HumanReview(
                requires_confirmation=True,
                confirmation_message="Deploy this release to production?",
                # Refusing the deploy stops the release; the default skips the step and goes on
                on_reject=OnReject.cancel,
            ),
        ),
        Step(name="restart", agent=release_agent),
    ],
)

agent_os = AgentOS(
    id="mcp-elicitation-os",
    description="AgentOS that asks the MCP client's user to resolve paused runs.",
    db=db,
    agents=[operations_agent],
    teams=[operations_team],
    workflows=[release_workflow],
    mcp=True,
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
