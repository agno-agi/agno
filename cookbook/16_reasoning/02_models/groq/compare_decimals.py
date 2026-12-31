"""Use DeepSeek to help Qwen compare two decimals."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek
from agno.models.groq import Groq

if __name__ == "__main__":
    agent = Agent(
        model=Groq(id="qwen/qwen3.6-27b", temperature=0.6, max_tokens=1024, top_p=0.95),
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Which decimal is larger, 9.11 or 9.9? Show the comparison using hundredths.",
        stream=True,
    )
