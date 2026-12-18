from agno.agent import Agent
from agno.models.genmagic import GenMagic

agent = Agent(
    model=GenMagic(id="google/gemma-4-31b-it:free"),
    markdown=True,
)
agent.print_response("Share a two-sentence summary of why pay-as-you-go API gateways help agent builders.")
