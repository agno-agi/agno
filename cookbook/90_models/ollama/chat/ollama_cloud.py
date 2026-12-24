"""Stream a response from Ollama Cloud. Set OLLAMA_API_KEY before running."""

from agno.agent import Agent
from agno.models.ollama import Ollama

agent = Agent(model=Ollama(id="gpt-oss:120b-cloud"))

if __name__ == "__main__":
    agent.print_response("What is the capital of France?", stream=True)
