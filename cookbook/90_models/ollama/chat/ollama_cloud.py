"""Send one prompt directly to Ollama Cloud. Requests can incur charges."""

from os import getenv

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.ollama import Ollama

    if not getenv("OLLAMA_API_KEY"):
        raise SystemExit("Set OLLAMA_API_KEY for the direct cloud API.")

    agent = Agent(model=Ollama(id="gpt-oss:120b", host="https://ollama.com"))
    agent.print_response(
        "Suggest a two-hour walking tour of Paris with three stops.",
        stream=True,
    )
