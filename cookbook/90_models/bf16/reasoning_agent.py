"""
BF16 Reasoning Agent
====================

Solve a multi-step reasoning problem with `reasoning_effort="high"`.
"""

from agno.agent import Agent
from agno.models.bf16 import BF16

task = (
    "Three missionaries and three cannibals need to cross a river. "
    "They have a boat that can carry up to two people at a time. "
    "If, at any time, the cannibals outnumber the missionaries on either side of the river, "
    "the cannibals will eat the missionaries. "
    "How can all six people get across the river safely? Provide a step-by-step solution."
)

agent = Agent(
    model=BF16(id="zai-org/glm-5.3-uncensored", reasoning_effort="high"),
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response(task, stream=True, show_full_reasoning=True)
