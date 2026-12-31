"""Ask DeepSeek R1 on Ollama to solve quadratic equations in Python."""

from os import getenv

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.ollama import Ollama

    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    agent = Agent(model=Ollama(host="http://localhost:11434", id="deepseek-r1:14b"))
    agent.print_response(
        "Write a Python function to find the real roots of a quadratic equation. "
        "Explain the formula and show the roots of x² - 5x + 6 = 0.",
        stream=True,
    )
