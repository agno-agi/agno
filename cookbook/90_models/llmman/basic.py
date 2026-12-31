"""Compare a complete answer with a streamed answer from the same local model."""

from agno.agent import Agent
from agno.models.llmman import Llmman

if __name__ == "__main__":
    agent = Agent(model=Llmman(id="qwen3:0.6b-q4_K_M"))
    prompt = "Tell me a two-sentence story about a lighthouse during a storm."

    result = agent.run(prompt)
    result.raise_for_status()
    print("Complete response")
    print(result.content)

    print("Streamed response")
    agent.print_response(prompt, stream=True)
