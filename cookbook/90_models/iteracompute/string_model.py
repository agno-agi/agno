"""
IteraCompute String Model
=========================

Create an IteraCompute agent using `model="iteracompute:<model-id>"`.
"""

from agno.agent import Agent

agent = Agent(model="iteracompute:moonshotai/kimi-k3", markdown=True)

if __name__ == "__main__":
    agent.print_response(
        "Explain why tool-calling agents need conversation history.",
        stream=True,
    )
