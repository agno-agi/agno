"""Send an Open Responses request to a local Ollama server."""

from agno.agent import Agent
from agno.models.openai import OpenResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenResponses(
            id="gpt-oss:20b",
            base_url="http://127.0.0.1:11434/v1",
            # Local Ollama accepts a placeholder for the client's required key.
            api_key="ollama",
        ),
    )
    agent.print_response("Write a two-sentence mystery set in a lighthouse.")
