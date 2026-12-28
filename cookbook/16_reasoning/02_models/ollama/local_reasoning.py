"""Time two local Ollama models on the same problem."""

from time import perf_counter

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.ollama import Ollama

    first = Agent(
        model=Ollama(host="http://localhost:11434", api_key=None, id="qwq:32b")
    )
    second = Agent(
        model=Ollama(host="http://localhost:11434", api_key=None, id="deepseek-r1:8b")
    )
    question = "What is 23 times 47? Give a quick arithmetic check."
    for label, agent in [("QwQ", first), ("DeepSeek R1", second)]:
        start = perf_counter()
        response = agent.run(question)
        response.raise_for_status()
        print(f"{label} ({perf_counter() - start:.2f} seconds)")
        print(response.content)
    print("Expected:", 23 * 47)
