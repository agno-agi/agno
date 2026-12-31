"""Complete a run when a tool finds a value above the limit."""

from agno.agent import Agent
from agno.exceptions import StopAgentRun


def check_condition(value: int) -> str:
    """Check a value against a limit of 100."""
    if value > 100:
        raise StopAgentRun(f"{value} exceeds the limit of 100.")
    return f"{value} is within the limit."


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[check_condition],
    instructions="Check the supplied number once with check_condition.",
)

if __name__ == "__main__":
    result = agent.run("Check 150.")
    result.raise_for_status()
    print("Run status", result.status.value)
    for call in result.tools or []:
        print(call.tool_name, call.result)
