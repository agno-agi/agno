"""Save one sample preference to a new user in a Mem0 Platform project."""

import argparse
import json
import os
from uuid import uuid4

from agno.agent import Agent

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--save",
        action="store_true",
        help="Use OpenAI and write to Mem0. Charges may apply.",
    )
    if not parser.parse_args().save:
        print("Use a dedicated Mem0 project. The demo leaves a stored preference.")
        parser.print_help()
        raise SystemExit

    if not os.getenv("MEM0_API_KEY") or not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set MEM0_API_KEY and OPENAI_API_KEY for this example.")
    if os.getenv("MEM0_ORG_ID") or os.getenv("MEM0_PROJECT_ID"):
        raise SystemExit(
            "Unset MEM0_ORG_ID and MEM0_PROJECT_ID for the Platform client."
        )

    from agno.tools.mem0 import Mem0Tools

    user_id = f"recipe-demo-{uuid4().hex}"
    memory = Mem0Tools(
        user_id=user_id,
        infer=False,
        enable_search_memory=False,
        enable_get_all_memories=False,
        enable_delete_all_memories=False,
        stop_after_tool_call_tools=["add_memory"],
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[memory],
        tool_choice="required",
        tool_call_limit=1,
        instructions="""\
Save the user's stated preference using add_memory once.
Use their words and do not infer any additional details.""",
    )
    print("Demo user:", user_id)
    answer = agent.run("I prefer vegetarian meals for dinner.")
    answer.raise_for_status()
    if not answer.tools or answer.tools[0].tool_call_error:
        raise SystemExit("No successful memory call.")
    result = answer.tools[0].result
    if not result or result.startswith("Error"):
        raise SystemExit("Mem0 did not accept the preference.")
    print("Mem0 response:", json.loads(result))
