"""Let a smaller model choose a reviewer for an interval-merging algorithm."""

from agno.agent import Agent
from agno.tools.advisor import AdvisorTools

if __name__ == "__main__":
    review = AdvisorTools(
        advisors=["anthropic:claude-sonnet-4-6", "openai:gpt-6.1-terra"],
        descriptions={
            "claude-sonnet-4-6": "Check code for correctness and missed edge cases.",
            "gpt-6.1-terra": "Compare design options and implementation plans.",
        },
        ask_all_advisors=False,
    )
    agent = Agent(
        model="openai:gpt-5-mini",
        tools=[review],
        tool_call_limit=1,
        instructions="""\
Draft the solution and choose the advisor best suited to the difficult part.
Ask that advisor to review the draft with a self-contained prompt.
Use the corrections you agree with. Explain the edge case you checked.
""",
    )
    result = agent.run(
        "Write a Python function to merge overlapping closed intervals. "
        "What happens if two intervals share an endpoint?"
    )
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the review.")
    call = result.tools[0]
    if (
        call.tool_call_error
        or not call.result
        or call.result.startswith(("Error asking advisor", "Error: unknown advisor"))
    ):
        raise RuntimeError(
            "No review received. Check the advisor name and credentials."
        )
    print("Reviewer:", (call.tool_args or {}).get("advisor"))
    print("Review:", call.result)
    print("Final answer:", result.content)
