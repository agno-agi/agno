"""Pass your own Ollama client to an agent."""

from os import getenv

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.ollama import Ollama
    from ollama import Client

    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    client = Client(host="http://localhost:11434", timeout=60.0)
    agent = Agent(model=Ollama(id="llama3.1:8b", client=client))
    agent.print_response("Give me three names for a neighborhood bakery.", stream=True)
