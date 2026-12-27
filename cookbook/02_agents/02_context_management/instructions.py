"""Use the UTC time in the system message to plan a call across time zones."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    add_datetime_to_context=True,
    timezone_identifier="Etc/UTC",
)

if __name__ == "__main__":
    agent.print_response("What time is it in UTC and in New York right now?")
