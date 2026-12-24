"""Ask DeepSeek R1 on Ollama to solve quadratic equations in Python."""

from agno.agent import Agent
from agno.models.ollama import Ollama

agent = Agent(model=Ollama(id="deepseek-r1:14b"))

if __name__ == "__main__":
    agent.print_response(
        "Write Python code to solve quadratic equations and explain the formula.",
        stream=True,
    )
