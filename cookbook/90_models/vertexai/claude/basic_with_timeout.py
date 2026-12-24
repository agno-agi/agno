"""Set a five-second timeout for Claude on Vertex AI."""

from agno.agent import Agent
from agno.models.vertexai.claude import Claude

if __name__ == "__main__":
    agent = Agent(model=Claude(id="claude-sonnet-4@20250514", timeout=5))

    agent.print_response("Tell a two-sentence horror story.")
