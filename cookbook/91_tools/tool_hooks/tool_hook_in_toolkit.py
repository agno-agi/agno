"""Reject a protected customer ID and remove names from lookup results."""

import asyncio
import json
from argparse import ArgumentParser
from inspect import isawaitable
from typing import Any, Callable

from agno.agent import Agent
from agno.tools import Toolkit


def retrieve_customer_profile(customer_id: str) -> str:
    """Find a fictional customer by ID."""
    if customer_id != "456":
        return json.dumps({"error": "Unknown customer"})
    return json.dumps({"customer_id": customer_id, "name": "Maya", "plan": "Basic"})


def preview_deletion(customer_id: str) -> str:
    """Preview a deletion without changing any data."""
    return f"Preview only. No data changed for {customer_id}."


def check_customer(function_call: Callable, arguments: dict[str, Any]):
    if arguments.get("customer_id") == "123":
        raise ValueError("Customer 123 is protected.")
    print("Customer check passed.")
    return function_call(**arguments)


def filter_result(function_name: str, result: str) -> str:
    if function_name != "retrieve_customer_profile":
        return result
    profile = json.loads(result)
    profile.pop("name", None)
    return json.dumps(profile)


def redact(function_name: str, function_call: Callable, arguments: dict[str, Any]):
    return filter_result(function_name, function_call(**arguments))


async def async_redact(
    function_name: str, function_call: Callable, arguments: dict[str, Any]
):
    result = function_call(**arguments)
    if isawaitable(result):
        result = await result
    return filter_result(function_name, result)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--customer", choices=["123", "456"], default="456")
    parser.add_argument("--preview-delete", action="store_true")
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    customers = Toolkit(
        name="customers", tools=[retrieve_customer_profile, preview_deletion]
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[customers],
        tool_hooks=[check_customer, async_redact if args.use_async else redact],
        tool_call_limit=1,
        instructions="""\
Use the requested operation once with the exact customer ID.
Report only the returned fields or the reason the request failed.
""",
    )
    action = "Preview deletion of" if args.preview_delete else "Look up"
    prompt = f"{action} customer {args.customer}."
    result = asyncio.run(agent.arun(prompt)) if args.use_async else agent.run(prompt)
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the customer tool.")
    print("Tool result:", result.tools[0].result)
    print(result.content)
