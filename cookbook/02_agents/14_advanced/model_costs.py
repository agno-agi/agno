"""
Model costs
===========

Run a real agent against a fixed local response. No API key or network is needed.
"""

import httpx
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.pricing import ModelPricing, register_pricing
from openai import OpenAI


def local_response(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "example",
            "object": "response",
            "created_at": 1,
            "status": "completed",
            "model": "gpt-6.1-terra",
            "output": [
                {
                    "id": "reply",
                    "role": "assistant",
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": "Paris", "annotations": []}
                    ],
                }
            ],
            "usage": {
                "input_tokens": 1000,
                "input_tokens_details": {
                    "cached_tokens": 400,
                    "cache_write_tokens": 200,
                },
                "output_tokens": 100,
                "output_tokens_details": {"reasoning_tokens": 30},
                "total_tokens": 1100,
            },
        },
    )


def show_cost(agent: Agent) -> None:
    metrics = agent.run("What is the capital of France?").metrics
    if metrics is None:
        return
    if metrics.cost is None:
        print("Cost unknown")
    elif metrics.unpriced_calls:
        print(f"Known subtotal ${metrics.cost:.6f}")
    else:
        print(f"Cost ({metrics.cost_source}) ${metrics.cost:.6f}")
    print(
        "Priced calls", metrics.priced_calls, "Unpriced calls", metrics.unpriced_calls
    )


if __name__ == "__main__":
    with httpx.Client(transport=httpx.MockTransport(local_response)) as transport:
        client = OpenAI(api_key="offline", http_client=transport)
        model = OpenAIResponses(id="gpt-6.1-terra", client=client)
        agent = Agent(model=model, telemetry=False)
        show_cost(agent)

        # Rates are USD per million tokens. Configure these once at startup in an application.
        register_pricing(
            "OpenAI",
            model.id,
            ModelPricing(input=0.8, output=4, cached_input=0.04, cache_write=1),
        )
        try:
            show_cost(agent)
        finally:
            register_pricing("OpenAI", model.id, None)
