"""Generate a two-sentence story using a Mistral deployment on Azure Foundry.

Use a Mistral chat deployment available in your resource. Set FOUNDRY_BASE_URL
to the OpenAI-compatible endpoint ending in /openai/v1.
"""

from os import environ

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.openai.like import OpenAILike

    agent = Agent(
        model=OpenAILike(
            id=environ["FOUNDRY_DEPLOYMENT"],
            api_key=environ["FOUNDRY_API_KEY"],
            base_url=environ["FOUNDRY_BASE_URL"],
        )
    )
    agent.print_response(
        "Write a two-sentence mystery about a missing train ticket. "
        "Reveal the explanation in the second sentence.",
        stream=True,
    )
