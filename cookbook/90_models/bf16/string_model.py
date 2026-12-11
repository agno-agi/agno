"""
BF16 String Model Shorthand
===========================

Create a bf16.ai-backed agent using the "bf16:<model-id>" string shorthand.
"""

from agno.agent import Agent

agent = Agent(
    model="bf16:deepseek/deepseek-v4.1-flash-uncensored",
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response(
        "Explain how OpenAI-compatible model gateways handle streaming SSE."
    )
