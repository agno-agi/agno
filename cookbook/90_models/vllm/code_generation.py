"""Ask DeepSeek Coder on vLLM for a Python implementation of Fibonacci.

Set VLLM_BASE_URL and VLLM_API_KEY for the server in this folder's README.
The example prints the generated code without running it.
"""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.vllm import VLLM

    agent = Agent(
        model=VLLM(id="deepseek-ai/deepseek-coder-6.7b-instruct"),
        instructions="""\
Use an iterative Python implementation with constant extra space.
Include examples for zero, one and ten.
""",
    )
    agent.print_response(
        "Write a function that returns the nth Fibonacci number, starting with F(0) = 0.",
        stream=True,
    )
