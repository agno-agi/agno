"""Find Webex group spaces that your bot can see."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.webex import WebexTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WebexTools(enable_send_message=False)],
        instructions="""\
List rooms once. Keep only group spaces and sort their titles alphabetically.
Mark read-only spaces and distinguish an empty list from an API error.
""",
    )
    agent.print_response("Which group spaces can this bot see?", stream=True)
