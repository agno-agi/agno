"""Time a direct Groq request and a two-provider request."""

from time import perf_counter

from agno.agent import Agent
from agno.models.deepseek import DeepSeek
from agno.models.groq import Groq

if __name__ == "__main__":
    first = Agent(model=Groq(id="openai/gpt-oss-120b"))
    second = Agent(
        model=Groq(id="qwen/qwen3.6-27b"),
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    question = "What is 23 times 47? Give a quick arithmetic check."
    for label, agent in [
        ("GPT-OSS via Groq", first),
        ("Qwen via Groq with DeepSeek", second),
    ]:
        start = perf_counter()
        response = agent.run(question)
        response.raise_for_status()
        print(f"{label} ({perf_counter() - start:.2f} seconds)")
        print(response.content)
    print("Expected:", 23 * 47)
