"""
Inference.net String Model
==========================

Create an agent using the "inference-net:<model-id>" string shorthand.
"""

from agno.agent import Agent

agent = Agent(
    model="inference-net:glm-5.3",
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response(
        "Summarize the difference between TCP and UDP in two sentences."
    )
