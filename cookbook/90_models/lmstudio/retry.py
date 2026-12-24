"""Watch LM Studio retry a request with an intentionally invalid model ID.

Use a model served by your local instance to see a successful response.
"""

from agno.agent import Agent
from agno.models.lmstudio import LMStudio

agent = Agent(
    model=LMStudio(
        id="lmstudio-wrong-id",
        retries=3,
        delay_between_retries=1,
        exponential_backoff=True,
    ),
)

if __name__ == "__main__":
    agent.print_response("What is the capital of France?")
