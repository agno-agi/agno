"""Compare two ethical arguments using an Azure OpenAI o1 deployment."""

from os import getenv

from agno.agent import Agent
from agno.models.azure.openai_chat import AzureOpenAI

if __name__ == "__main__":
    deployment = getenv("AZURE_OPENAI_DEPLOYMENT")
    if not deployment:
        raise SystemExit("Set AZURE_OPENAI_DEPLOYMENT to your o1 deployment name.")

    agent = Agent(model=AzureOpenAI(id="o1", azure_deployment=deployment))
    agent.print_response(
        "A trolley will hit five people unless diverted onto a track with one person. "
        "Draw the two routes in ASCII and compare the arguments for each choice.",
        stream=False,
    )
