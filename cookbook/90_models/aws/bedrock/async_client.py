"""Pass an open Bedrock client to Agno and close it after the agent finishes."""

import asyncio
import os


async def main() -> None:
    import aioboto3
    from agno.agent import Agent
    from agno.models.aws import AwsBedrock

    session = aioboto3.Session()
    async with session.client(
        "bedrock-runtime", region_name=os.environ["AWS_REGION"]
    ) as client:
        agent = Agent(model=AwsBedrock(id="amazon.nova-pro-v1:0", async_client=client))
        response = await agent.arun("Write a two-sentence story about a lighthouse.")
        response.raise_for_status()
        print(response.content)


if __name__ == "__main__":
    asyncio.run(main())
