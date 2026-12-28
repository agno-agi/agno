"""Replace a customer ID with a profile from session state before a tool runs."""

import json
from argparse import ArgumentParser
from typing import Any, Callable

from agno.agent import Agent
from agno.run import RunContext
from agno.tools import Toolkit


def describe_plan(customer: str) -> str:
    """Look up the plan for a customer. Pass the customer ID as a string."""
    profile = json.loads(customer)
    return f"{profile['plan']} plan with {profile['seats']} seats"


def resolve_customer(
    run_context: RunContext, function_call: Callable, arguments: dict[str, Any]
):
    profiles = (run_context.session_state or {}).get("customer_profiles", {})
    customer_id = arguments["customer"]
    if customer_id not in profiles:
        raise ValueError(f"Unknown customer {customer_id}.")
    arguments["customer"] = json.dumps(profiles[customer_id])
    return function_call(**arguments)


def trace_call(function_name: str, function_call: Callable, arguments: dict[str, Any]):
    print("Starting", function_name)
    result = function_call(**arguments)
    print("Finished", function_name)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="456", choices=["123", "456", "789"])
    args = parser.parse_args()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[Toolkit(name="billing", tools=[describe_plan])],
        tool_hooks=[resolve_customer, trace_call],
        session_state={
            "customer_profiles": {
                "123": {"plan": "Basic", "seats": 2},
                "456": {"plan": "Team", "seats": 8},
            }
        },
        tool_call_limit=1,
        instructions="""\
Call describe_plan once with the supplied customer ID.
Report the plan and seat count or explain why the lookup failed.
""",
    )
    result = agent.run(f"What plan does customer {args.customer} have?")
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the plan lookup.")
    print("Tool result:", result.tools[0].result)
    print(result.content)
