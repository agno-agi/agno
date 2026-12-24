"""Review a Studio draft in the console before the agent saves it.

Use --auto for sample answers and approval of the requested draft.
"""

import argparse
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.registry import Registry
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.tools.calculator import CalculatorTools
from agno.tools.reasoning import ReasoningTools
from agno.tools.studio import StudioTools
from agno.tools.user_control_flow import UserControlFlowTools
from agno.tools.user_feedback import UserFeedbackTools

TOOL_NAMES = ["calculator", "reasoning_tools"]
AUTO_INSTRUCTIONS = "Check arithmetic with the calculator and explain each step."

DEMO_USER_ID = "console-hitl-user"

DB_DIR = Path(__file__).parent / "tmp"


def choose_tools(requirement: RunRequirement, auto: bool) -> list[str]:
    questions = requirement.user_feedback_schema or []
    if len(questions) != 1:
        raise ValueError("Ask one tool question at a time.")
    question = questions[0]
    labels = [option.label for option in question.options or []]
    if sorted(labels) != TOOL_NAMES or not question.multi_select:
        raise ValueError(
            "Offer calculator and reasoning_tools as a multi-select question."
        )
    print(question.question)
    if auto:
        selected = ["calculator"]
    else:
        for index, label in enumerate(labels, 1):
            print(index, label)
        choices = {
            item.strip()
            for item in input("Select tools by number (1, 2 or both): ").split(",")
        }
        if not choices <= {"1", "2"}:
            raise ValueError("Use 1, 2 or 1,2.")
        selected = [label for i, label in enumerate(labels, 1) if str(i) in choices]
    requirement.provide_user_feedback({question.question: selected})
    print("Selected:", selected)
    return selected


def matches_draft(
    args: dict, component_id: str, tools: list[str], instructions: str
) -> bool:
    """Approve only the requested settings. Never publish from this example."""
    return (
        args.get("name") == component_id
        and args.get("component_id", component_id) == component_id
        and args.get("publish", False) is False
        and args.get("model_id", "gpt-6.1-terra") == "gpt-6.1-terra"
        and args.get("tool_names") == tools
        and args.get("instructions") == instructions
        and args.keys()
        <= {"name", "component_id", "publish", "model_id", "tool_names", "instructions"}
    )


def run_console_demo(auto: bool = False) -> None:
    """Resolve feedback, input, and confirmation pauses in one run."""
    db = SqliteDb(
        id="studio-hitl-console-db",
        db_file=str(DB_DIR / "studio_hitl_console.db"),
    )

    registry = Registry(
        name="Console HITL Studio Registry",
        tools=[CalculatorTools(), ReasoningTools()],
        models=[OpenAIResponses(id="gpt-6.1-terra")],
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
                include_tools=["list_models", "list_tools", "create_agent"],
                # Keep confirmation on destructive operations if you expand include_tools.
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
Help the user design one draft agent. Discover the tools and models first.
Use ask_user for one multi-select question with exactly calculator and reasoning_tools.
Use get_user_input for one field named instructions with field_type str.
Wait for both answers before calling create_agent. Copy the chosen tool names
and instructions verbatim. Use gpt-6.1-terra, the requested name and ID,
and publish=false. Do not supply other settings. If declined, stop.
""",
        db=db,
        tool_call_limit=12,
    )

    component_id = f"console-math-guide-{uuid4().hex[:8]}"
    run = studio_agent.run(
        f"Create an agent with name and ID '{component_id}'.",
        user_id=DEMO_USER_ID,
    )
    selected: list[str] = []
    instructions = ""
    approved: bool | None = None
    for _ in range(6):
        if not run.is_paused:
            break
        if not run.active_requirements:
            raise RuntimeError("No active request to answer.")
        for request in run.active_requirements:
            tool = request.tool_execution
            if not tool or approved is not None:
                raise RuntimeError("Only one draft decision is allowed.")
            if request.needs_user_feedback and tool.tool_name == "ask_user":
                selected = choose_tools(request, auto)
            elif request.needs_user_input and tool.tool_name == "get_user_input":
                fields = request.user_input_schema or []
                if (
                    len(fields) != 1
                    or fields[0].name != "instructions"
                    or fields[0].field_type not in (str, "str")
                    or fields[0].value is not None
                ):
                    raise ValueError(
                        "Only a single text field named instructions is supported."
                    )
                instructions = (
                    AUTO_INSTRUCTIONS if auto else input("Agent instructions: ").strip()
                )
                if not instructions:
                    raise ValueError("Please supply instructions.")
                request.provide_user_input({"instructions": instructions})
            elif request.needs_confirmation and tool.tool_name == "create_agent":
                if (
                    not selected
                    or not instructions
                    or not matches_draft(
                        tool.tool_args or {}, component_id, selected, instructions
                    )
                ):
                    raise RuntimeError(
                        "The proposed draft differs from your choices. No approval sent."
                    )
                print("Proposed draft:", tool.tool_args)
                approved = (
                    auto or input("Save this draft? [y/N] ").strip().lower() == "y"
                )
                if approved:
                    request.confirm()
                else:
                    request.reject("Do not save this draft.")
            else:
                raise RuntimeError(
                    "This demo only answers tool selection, instructions and draft creation."
                )

        run = studio_agent.continue_run(
            run_id=run.run_id, requirements=run.requirements, user_id=DEMO_USER_ID
        )

    if run.is_paused:
        raise RuntimeError("Stopped after six continuations.")
    if run.status != RunStatus.completed or approved is None:
        raise RuntimeError(
            f"Run {run.run_id} ended with {run.status.value} without completing the review."
        )

    component = db.get_component(component_id, user_id=DEMO_USER_ID)
    if approved:
        if (
            not component
            or component.get("user_id") != DEMO_USER_ID
            or component.get("current_version") is not None
        ):
            raise RuntimeError(
                "Could not verify an unpublished draft for the console user."
            )
        print("Saved draft:", component_id, "Owner:", component["user_id"])
    elif component:
        raise RuntimeError("A rejected draft was saved.")
    else:
        print("Draft declined. Nothing saved.")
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
