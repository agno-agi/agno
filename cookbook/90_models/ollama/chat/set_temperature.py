"""Change the temperature to compare the variety of short stories from Llama."""

from agno.agent import Agent
from agno.models.ollama import Ollama

agent = Agent(model=Ollama(id="llama3.2", options={"temperature": 0.5}))

if __name__ == "__main__":
    agent.print_response("Tell a two-sentence horror story.", stream=True)
