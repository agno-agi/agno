from agno.agent import Agent

agent = Agent(
    model="genmagic:google/gemma-4-31b-it:free",
    markdown=True,
)
agent.print_response("Write a haiku about clean software interfaces.")
