"""Ask DeepSeek Coder on vLLM for a Python implementation of Fibonacci.

Start the model with vllm serve deepseek-ai/deepseek-coder-6.7b-instruct.
"""

from agno.agent import Agent
from agno.models.vllm import VLLM

agent = Agent(
    model=VLLM(id="deepseek-ai/deepseek-coder-6.7b-instruct"),
    instructions="You are an expert Python developer.",
)

if __name__ == "__main__":
    agent.print_response(
        "Write a Python function that returns the nth Fibonacci number using dynamic programming.",
        stream=True,
    )
