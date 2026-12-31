"""Search for recent news from France using Inception Mercury 2."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.inception import Inception
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Inception(id="mercury-2"),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search the web for a recent news story about France.
Summarize the story in two sentences and link to the article.
Include the publication date if the source gives one.
""",
    )
    question = "What has happened recently in France?"
    agent.print_response(question, stream=True)
