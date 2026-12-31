"""Send a prompt through Azure OpenAI Responses.

Set AZURE_OPENAI_API_KEY and AZURE_OPENAI_ENDPOINT. Set AZURE_DEPLOYMENT
to the name of your deployment. OPENAI_API_VERSION is optional.
"""

from os import getenv

from agno.agent import Agent
from agno.models.azure.openai_responses import AzureOpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=AzureOpenAIResponses(id=getenv("AZURE_DEPLOYMENT", "gpt-5.6-luna")),
    )
    agent.print_response(
        "Explain why regression tests matter using one example of a bug that could return.",
        stream=True,
    )
