"""Generate a short story with a Cohere deployment on Azure AI Foundry."""

from agno.agent import Agent
from agno.models.azure import AzureAIFoundry

if __name__ == "__main__":
    agent = Agent(model=AzureAIFoundry(id="Cohere-command-r-08-2024"))

    agent.print_response("Tell a two-sentence horror story.", stream=True)
