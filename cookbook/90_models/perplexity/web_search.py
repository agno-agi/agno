"""Ask Perplexity for the latest US headlines."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.perplexity import Perplexity

    agent = Agent(model=Perplexity(id="sonar-pro"))

    agent.print_response(
        "Summarize two US headlines from the past day. Include the publication date and source link for each.",
        stream=True,
    )
