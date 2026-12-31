"""Give Gemini a custom brief for reviewing a maintenance announcement."""

from agno.agent import Agent
from agno.tools.advisor import AdvisorTools

if __name__ == "__main__":
    from agno.models.google import Gemini

    review = AdvisorTools(
        advisors=[Gemini(id="gemini-3.7-flash")],
        ask_all_advisors=False,
        system_message="""\
You edit maintenance announcements for customers.
Check the date, UTC time range, affected feature and next steps.
Flag missing details and suggest a concrete edit without inventing facts.
""",
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[review],
        tool_call_limit=1,
        instructions="""\
Ask the advisor to check the original notice. Include it as context.
Use the review to rewrite the notice in two sentences.
""",
    )
    result = agent.run(
        "Review this notice: On 12 March 2027 between 08:00 and 08:30 UTC, "
        "report exports will pause. Try again after 08:30 UTC."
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
