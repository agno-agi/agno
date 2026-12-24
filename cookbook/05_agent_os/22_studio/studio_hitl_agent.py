"""Review a Studio draft in the console before the agent saves it.

Use --auto for sample answers and approval of the requested draft.
"""

import argparse
from pathlib import Path
from typing import Any
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIResponses
from agno.registry import Registry
from agno.tools.calculator import CalculatorTools
from agno.tools.reasoning import ReasoningTools
from agno.tools.studio import StudioTools
from agno.tools.user_control_flow import UserControlFlowTools
from agno.tools.user_feedback import UserFeedbackTools

AUTO_INSTRUCTIONS = "Explain reliable research methods in concise steps."

# Components created during a run are OWNED by the run's user: only that user
# can edit or archive them. Drafts answer component_not_found to other scoped
# users; published components are readable and runnable platform-wide.
DEMO_USER_ID = "console-hitl-user"

DB_DIR = Path(__file__).parent / "tmp"


def resolve_feedback(requirement: Any, auto: bool) -> None:
    """Resolve one structured feedback requirement."""
    selections: dict[str, list[str]] = {}
    for question in requirement.user_feedback_schema or []:
        options = question.options or []
        labels = [option.label for option in options]
        print(f"\n{question.header or 'Question'}: {question.question}")
        for index, option in enumerate(options, 1):
            print(f"  {index}. {option.label}")

        if auto:
            selected = ["calculator"] if "calculator" in labels else labels[:1]
        else:
            raw = input("Select options (comma-separated numbers): ")
            indices = [
                int(value.strip()) - 1
                for value in raw.split(",")
                if value.strip().isdigit()
            ]
            selected = [labels[index] for index in indices if 0 <= index < len(labels)]
        selections[question.question] = selected
        print(f"Selected: {selected}")
    requirement.provide_user_feedback(selections)


def resolve_input(requirement: Any, auto: bool) -> None:
    """Resolve every free-text field in one user-input requirement."""
    values: dict[str, str] = {}
    for field in requirement.user_input_schema or []:
        if field.value is not None:
            continue
        print(f"\nInput needed: {field.name}")
        values[field.name] = AUTO_INSTRUCTIONS if auto else input("Your answer: ")
    requirement.provide_user_input(values)


def resolve_confirmation(requirement: Any, auto: bool, component_id: str) -> bool:
    """Approve or reject the pending create_agent call."""
    tool = requirement.tool_execution
    if tool is None:
        raise RuntimeError("Confirmation requirement did not include a tool")
    print(f"\nConfirmation needed: {tool.tool_name}")
    print(f"Arguments: {tool.tool_args}")
    args = tool.tool_args or {}
    if auto and (
        tool.tool_name != "create_agent"
        or (args.get("component_id") or args.get("name")) != component_id
        or args.get("publish")
    ):
        raise RuntimeError("Automatic approval is limited to the requested draft")
    approved = auto or input("Approve? (y/n): ").strip().lower() == "y"
    if approved:
        requirement.confirm()
    else:
        requirement.reject("The user rejected this component.")
    return approved


def run_console_demo(auto: bool = False) -> None:
    """Resolve feedback, input, and confirmation pauses in one run."""
    db = SqliteDb(
        id="studio-hitl-console-db",
        db_file=str(DB_DIR / "studio_hitl_console.db"),
    )

    registry = Registry(
        name="Console HITL Studio Registry",
        tools=[CalculatorTools(), ReasoningTools()],
        models=[
            OpenAIResponses(id="gpt-6.1-terra"),
            Claude(id="claude-sonnet-4-6"),
        ],
        dbs=[db],
    )

    studio_agent = Agent(
        id="studio-hitl-console-agent",
        name="Console HITL Studio Agent",
        model="openai:gpt-6.1-terra",
        tools=[
            StudioTools(
                registry=registry,
                db=db,
                default_model_id="gpt-6.1-terra",
                # This list replaces the defaults. Keep the deletion safeguards.
                requires_confirmation_tools=[
                    "create_agent",
                    "archive_component",
                    "delete_version",
                ],
                create_teams=False,
                create_workflows=False,
            ),
            UserFeedbackTools(),
            UserControlFlowTools(),
        ],
        instructions="""\
Help the user compose one Agent from registry primitives.
Call list_tools and list_models first.
Ask which tools to use with one multi-select ask_user question.
Offer the buildable tools using the exact names from list_tools.
Request instructions with one string field in get_user_input.
Do not combine the missing tool and instruction questions in chat.
After both answers, call create_agent with the requested name and ID.
Leave the new agent as a draft: do not validate, publish, or run it.
""",
        db=db,
    )

    component_id = f"console-research-buddy-{uuid4().hex[:8]}"
    run = studio_agent.run(
        f"Create an agent with name and ID '{component_id}'.",
        user_id=DEMO_USER_ID,
    )
    observed: list[str] = []
    confirmation_approved: bool | None = None
    rounds = 0

    while run.is_paused:
        active_requirements = run.active_requirements
        if not active_requirements:
            raise RuntimeError("Paused run returned no active requirements")
        for requirement in active_requirements:
            if requirement.needs_user_feedback:
                resolve_feedback(requirement, auto)
                observed.append("user_feedback")
            elif requirement.needs_user_input:
                resolve_input(requirement, auto)
                observed.append("user_input")
            elif requirement.needs_confirmation:
                confirmation_approved = resolve_confirmation(
                    requirement, auto, component_id
                )
                observed.append("confirmation")
            else:
                raise RuntimeError(f"Unsupported requirement: {requirement}")

        run = studio_agent.continue_run(
            run_id=run.run_id,
            requirements=run.requirements,
            user_id=DEMO_USER_ID,
        )
        rounds += 1
        if rounds > 6:
            raise RuntimeError(
                "Studio Agent did not finish after six continuation rounds"
            )

    expected = ["user_feedback", "user_input", "confirmation"]
    if observed != expected:
        raise RuntimeError(f"Expected pause sequence {expected}, observed {observed}")
    component = db.get_component(component_id, user_id=DEMO_USER_ID)
    if confirmation_approved and component is None:
        raise RuntimeError("Confirmed create_agent call did not persist the component")
    if confirmation_approved is False and component is not None:
        raise RuntimeError(
            "Rejected create_agent call unexpectedly persisted a component"
        )

    print(f"\nPause sequence: {observed}")
    print(f"Final run: {run.run_id} -> {run.status.value}")
    print(
        f"Component outcome: {component_id} "
        f"({'created' if component is not None else 'not created'})"
    )
    if component is not None:
        if (
            component.get("user_id") != DEMO_USER_ID
            or component.get("current_version") is not None
        ):
            raise RuntimeError("Expected a draft owned by the console user")
        # A confirmed create still writes a DRAFT: current_version stays unset
        # until publish_component promotes version 1.
        versions = db.list_configs(component_id, include_config=False)
        print(f"Owner: {component.get('user_id')}")
        print(f"Stages: {[version.get('stage') for version in versions]}")
        print(f"Current version: {component.get('current_version')}")
    print(run.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Resolve each pause with deterministic demo answers.",
    )
    args = parser.parse_args()
    run_console_demo(auto=args.auto)
