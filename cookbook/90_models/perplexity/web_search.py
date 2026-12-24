"""Ask Perplexity for the latest US headlines."""

from agno.agent import Agent
from agno.models.perplexity import Perplexity

if __name__ == "__main__":
    agent = Agent(model=Perplexity(id="sonar-pro"))

    agent.print_response("What are the two biggest US news stories today?", stream=True)
