"""Ask Claude and Gemini to review an architecture recommendation."""

import json

from agno.agent import Agent
from agno.tools.advisor import AdvisorTools

if __name__ == "__main__":
    from agno.models.anthropic import Claude
    from agno.models.google import Gemini

    review = AdvisorTools(
        advisors=[Claude(id="claude-sonnet-4-6"), Gemini(id="gemini-3.7-flash")],
        descriptions={
            "claude-sonnet-4-6": "Review deployment and operational risks.",
            "gemini-3.7-flash": "Review the impact on a small team.",
        },
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[review],
        tool_call_limit=1,
        instructions="""\
Call ask_all_advisors once. Include the team size and your draft in the context.
Weigh both reviews and explain a tradeoff that could change your recommendation.
""",
    )
    result = agent.run(
        "Should a three-person team start a new booking app with a monolith or microservices?"
    )
    result.raise_for_status()
    if not result.tools or result.tools[0].tool_name != "ask_all_advisors":
        raise RuntimeError("The agent skipped the joint review.")
    call = result.tools[0]
    if call.tool_call_error or not call.result:
        raise RuntimeError("The advisor call failed.")
    for advisor, feedback in json.loads(call.result).items():
        if not feedback or feedback.startswith("Error asking advisor"):
            raise RuntimeError(
                f"No review from {advisor}. Check the model and credentials."
            )
        print(advisor, feedback)
    print("Final answer:", result.content)
