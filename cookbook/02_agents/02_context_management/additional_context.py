"""Give an agent the support schedule it needs to answer a customer."""

from agno.agent import Agent

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        additional_context="""\
Standard support is available Monday through Friday, 09:00 to 17:00 UTC.
Outside those hours, customers can leave a message for the next business day.
""",
    )
    reply = agent.run(
        "Can I reach standard support on Saturday? What can I do instead?"
    )
    reply.raise_for_status()
    print(reply.content)
