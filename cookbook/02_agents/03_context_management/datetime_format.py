"""Show New York time with the UTC offset in the agent's context."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    add_datetime_to_context=True,
    datetime_format="%Y-%m-%dT%H:%M:%S%z",
    timezone_identifier="America/New_York",
)

if __name__ == "__main__":
    agent.print_response(
        "Repeat the timestamp in your context, including the offset.", stream=True
    )
