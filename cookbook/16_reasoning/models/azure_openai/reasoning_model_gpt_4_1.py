"""Give GPT-4.1 a separate reasoning pass on Azure."""

import os

from agno.agent import Agent
from agno.models.azure.openai_chat import AzureOpenAI

if __name__ == "__main__":
    # GPT-4.1 writes the answer. Only a native reasoning model can run the first pass.
    agent = Agent(
        model=AzureOpenAI(
            id="gpt-4.1",
            azure_deployment=os.getenv("AZURE_RESPONSE_DEPLOYMENT", "gpt-4.1"),
        ),
        reasoning_model=AzureOpenAI(
            id="gpt-5.2",
            azure_deployment=os.getenv("AZURE_REASONING_DEPLOYMENT", "gpt-5.2"),
            reasoning_effort="medium",
        ),
    )
    agent.print_response(
        "A runaway trolley will hit five people unless you divert it onto a track with "
        "one person. Draw the two choices in ASCII, then compare the utilitarian and "
        "duty-based arguments.",
        stream=True,
    )
