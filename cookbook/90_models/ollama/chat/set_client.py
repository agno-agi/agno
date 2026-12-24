"""Pass your own Ollama client to an agent."""

from agno.agent import Agent
from agno.models.ollama import Ollama
from ollama import Client

if __name__ == "__main__":
    client = Client(host="http://localhost:11434")
    agent = Agent(model=Ollama(id="llama3.1:8b", client=client))
    agent.print_response("Tell a two-sentence horror story.", stream=True)
