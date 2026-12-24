"""Challenge Phi-4 to tell a story in exactly ten words."""

from agno.agent import Agent
from agno.models.ollama import Ollama

agent = Agent(model=Ollama(id="phi4"))

if __name__ == "__main__":
    agent.print_response("Tell me a scary story in exactly ten words.", stream=True)
