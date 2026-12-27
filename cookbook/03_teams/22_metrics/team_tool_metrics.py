"""Compare team, member and tool metrics for a single inventory lookup."""

from agno.agent import Agent
from agno.team import Team


def stock_count(item: str) -> int:
    """Return the number of units on the sample shelf."""
    return {"pencils": 42, "pens": 18}.get(item.lower(), 0)


clerk = Agent(
    name="Clerk",
    id="clerk",
    model="openai:gpt-6.1-terra",
    tools=[stock_count],
    role="Use stock_count to answer inventory questions.",
)

team = Team(
    model="openai:gpt-6.1-terra",
    members=[clerk],
    instructions="Delegate inventory questions to Clerk and report the count.",
    store_member_responses=True,
)

if __name__ == "__main__":
    response = team.run("How many pencils are on the shelf?")
    response.raise_for_status()
    print(response.content)
    if response.metrics:
        print("Team tokens", response.metrics.total_tokens)
    for member in response.member_responses or []:
        if member.metrics:
            print("Member tokens", member.metrics.total_tokens)
        for call in member.tools or []:
            if call.metrics:
                print(call.tool_name, "seconds", call.metrics.duration)
