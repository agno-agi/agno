from agno.agent import Agent
from agno.models.vuto import Vuto

agent = Agent(
    model=Vuto(id="vuto-2"),
    markdown=True,
)

agent.print_response("Explain how HTTP 402 payment flows work in 3 bullet points.")
