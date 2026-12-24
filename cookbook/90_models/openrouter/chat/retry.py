"""See when OpenRouter requests stop retrying.

The invalid ID is intentional. Replace it with an available model ID to
try a normal request. Temporary failures can trigger up to three retries.
"""

from agno.agent import Agent
from agno.models.openrouter import OpenRouter

if __name__ == "__main__":
    agent = Agent(
        model=OpenRouter(
            id="openrouter-wrong-id",
            retries=3,
            delay_between_retries=1,
            exponential_backoff=True,
        ),
    )

    print("Agno retries HTTP 429 and 503. It stops on HTTP 400 and 404.")
    agent.print_response("What is the capital of France?")
