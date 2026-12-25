"""Ask two advisors for feedback concurrently during an asynchronous run."""

import asyncio
import json

from agno.agent import Agent
from agno.tools.advisor import AdvisorTools


async def main() -> None:
    from agno.models.anthropic import Claude
    from agno.models.google import Gemini

    review = AdvisorTools(
        advisors=[Claude(id="claude-sonnet-4-6"), Gemini(id="gemini-3.7-flash")],
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[review],
        tool_call_limit=1,
        instructions="""\
Call ask_all_advisors with your draft and a request to check the example.
Use their feedback to clarify the tradeoff during a network partition.
""",
    )
    result = await agent.arun(
        "Explain the CAP theorem using a replicated book catalog."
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


if __name__ == "__main__":
    asyncio.run(main())
