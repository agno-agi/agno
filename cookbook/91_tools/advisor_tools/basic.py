"""Ask Gemini to check an explanation of DNS before sharing it."""

from agno.agent import Agent
from agno.tools.advisor import AdvisorTools

if __name__ == "__main__":
    from agno.models.google import Gemini

    review = AdvisorTools(
        advisors=[Gemini(id="gemini-3.7-flash")], ask_all_advisors=False
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[review],
        tool_call_limit=1,
        instructions="""\
Draft an answer, then call ask_advisor with the draft as context.
Ask Gemini to check the role of the DNS cache. Use the feedback you agree with.
""",
    )
    result = agent.run("How does a browser find the IP address for example.com?")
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
