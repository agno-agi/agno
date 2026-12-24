"""Challenge Phi-4 to tell a story in exactly ten words."""

from os import getenv

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.ollama import Ollama

    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    agent = Agent(model=Ollama(host="http://localhost:11434", id="phi4"))
    agent.print_response(
        "Tell a mystery in exactly ten words. Include the word lighthouse.", stream=True
    )
