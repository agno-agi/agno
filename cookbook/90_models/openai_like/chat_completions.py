"""Send a Chat Completions request to Together with OpenAILike."""

from os import getenv

from agno.agent import Agent
from agno.models.openai.like import OpenAILike

if __name__ == "__main__":
    model_id = getenv("TOGETHER_MODEL_ID")
    api_key = getenv("TOGETHER_API_KEY")
    if not model_id or not api_key:
        raise SystemExit("Set TOGETHER_MODEL_ID and TOGETHER_API_KEY.")

    agent = Agent(
        model=OpenAILike(
            id=model_id,
            base_url="https://api.together.xyz/v1",
            api_key=api_key,
        ),
    )
    agent.print_response("Write a two-sentence mystery set in a lighthouse.")
