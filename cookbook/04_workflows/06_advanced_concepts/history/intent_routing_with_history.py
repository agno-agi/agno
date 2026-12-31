"""Switch support specialists while keeping the customer's earlier messages."""

import re

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.workflow import Router, Step, StepInput, Workflow


def specialist(name: str, role: str) -> Step:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=f"""\
You handle {role}. Identify your area of support in your reply.
Use the customer's previous messages for context. Suggest one next step.
Do not claim access to customer records.
""",
    )
    return Step(name=name, agent=agent, add_workflow_history=True)


def route_request(step_input: StepInput) -> str:
    words = set(re.findall(r"\w+", step_input.input.lower()))
    if words & {"billing", "charge", "invoice", "refund"}:
        return "Billing"
    if words & {"login", "error", "crash", "password"}:
        return "Technical"
    return "General"


if __name__ == "__main__":
    technical = specialist("Technical", "technical issues")
    billing = specialist("Billing", "billing questions")
    general = specialist("General", "general enquiries")
    workflow = Workflow(
        name="Customer support",
        db=InMemoryDb(),
        steps=[
            Router(
                name="Choose a specialist",
                selector=route_request,
                choices=[technical, billing, general],
            )
        ],
    )

    print("Try 'Login error on my Plus plan' then 'Can I get a refund for that plan?'")
    print("Use fictional details. Type exit to finish.")
    workflow.cli_app(session_id="support", user="Customer", emoji="", stream=True)
