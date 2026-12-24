"""Set a one-second timeout for Claude. Slow requests can fail before a reply
arrives."""

from agno.agent import Agent
from agno.models.anthropic import Claude

if __name__ == "__main__":
    agent = Agent(model=Claude(id="claude-sonnet-4-5-20250929", timeout=1.0))

    agent.print_response("Tell a two-sentence horror story.")
