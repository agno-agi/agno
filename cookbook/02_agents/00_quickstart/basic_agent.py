"""Turn a short update into a one-sentence summary."""

from agno.agent import Agent

agent = Agent(model="openai:gpt-6.1-terra")

if __name__ == "__main__":
    agent.print_response(
        "Summarize this update in one sentence for the workshop attendees. "
        "We moved Monday's workshop to Room 8. The start time is still 10 AM.",
        stream=True,
    )
