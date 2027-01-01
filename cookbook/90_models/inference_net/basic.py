"""
Inference.net Basic
===================

Minimal Inference.net agent showing sync, streaming, and async runs.

Set your API key from https://inference.net/dashboard/api-keys:

    export INFERENCE_API_KEY=***
"""

import asyncio

from agno.agent import Agent
from agno.models.inference_net import InferenceNet

agent = Agent(
    model=InferenceNet(id="deepseek-v4.1-flash-1017"),
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response(
        "Explain how prompt caching reduces prefill latency in two sentences."
    )
    agent.print_response(
        "Write a two-sentence summary of HTTP/2 multiplexing.", stream=True
    )
    asyncio.run(
        agent.aprint_response(
            "List three benefits of structured JSON output.", stream=True
        )
    )
