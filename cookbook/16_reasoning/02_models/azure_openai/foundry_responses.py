"""Compare two proofs using an Azure Foundry deployment and the Responses API."""

import os

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id=os.environ["AZURE_MODEL_DEPLOYMENT"],
            base_url=os.environ["AZURE_OPENAI_BASE_URL"],
            api_key=os.environ["AZURE_API_KEY"],
            reasoning_effort="medium",
            reasoning_summary="auto",
        )
    )
    agent.print_response(
        "Prove that the first n odd numbers sum to n squared. Compare a geometric "
        "proof with induction and check both for n = 5.",
        stream=True,
        stream_events=True,
    )
