import asyncio

from agno.agent import Agent, RunOutput
from agno.models.supertoken import SuperToken

agent = Agent(
    model=SuperToken(id="st/GLM-5.3-Flash"),
    markdown=True,
)

# Print the response in the terminal
agent.print_response("Share a 2 sentence horror story", stream=True)


async def main() -> None:
    # Print the response in the terminal
    await agent.aprint_response("Share a 2 sentence horror story", stream=True)


if __name__ == "__main__":
    asyncio.run(main())
